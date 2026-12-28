"""The orchestrator: glue between the TMS, the engine, the database and the channel.

Everything that has a side effect lives here; the engine only decides.

    ingest_ndr()       NDR from the TMS -> shipment row + conversation + first message
    customer_message() customer text -> engine -> replies, and TMS write-back if confirmed
    agent_message()    a desk agent writes in a conversation they took over
    tick()             background work: poll the TMS, reminders, hand-offs, retry writes
"""
import hashlib
import time
import logging
import secrets
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, select

from . import config
from .agent import engine
from .agent.dates import IST
from .agent.llm import LLMReader
from .agent.parser import parse
from .agent.safety import check_outgoing, mask_pii
from .db import (Conversation, Event, LLMCall, Message, OptOut, SessionLocal, Shipment, WriteBack,
                 utcnow)
from .tms.client import TMSClient, TMSError, idempotency_key
from .channels.voice import ADAPTER as VOICE
from .tms.demo import DEMO_KEY, demo_client

log = logging.getLogger("ndr")

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()
_llm = LLMReader()


def _lock(conv_id: str) -> threading.Lock:
    """One message at a time per conversation, so two quick replies can't both
    trigger a write."""
    with _locks_guard:
        return _locks.setdefault(conv_id, threading.Lock())


def tms_client(key: str | None = None) -> TMSClient:
    if key == DEMO_KEY:
        return demo_client()
    return TMSClient(config.TMS_BASE_URL, key or config.TMS_API_KEY)


def phone_hash(phone: str | None) -> str:
    digits = "".join(c for c in (phone or "") if c.isdigit())[-10:]
    return hashlib.sha256(("ndr-optout:" + digits).encode()).hexdigest()


def _parse_dt(v) -> Optional[datetime]:
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


def _as_aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def ndr_dict(s: Shipment) -> dict:
    """The shape the engine expects (same as the TMS NDR event)."""
    return {
        "ndr_id": s.ndr_id, "awb": s.awb, "brand": s.brand, "reason_code": s.reason_code,
        "courier_remark": s.courier_remark, "attempt_no": s.attempt_no, "cod_amount": s.cod_amount,
        "customer": {"name": s.customer_name, "preferred_language": s.preferred_language},
        "address": s.address, "items": s.items,
    }


def _ctx(db, conv: Conversation, ship: Shipment) -> engine.Ctx:
    brand = config.brand_config(ship.brand)
    client = tms_client(conv.tms_key)

    def pincode_ok(pin: str):
        ok = client.pincode_serviceable(pin)
        _event(db, conv, "pincode_checked", {"pincode": pin, "serviceable": ok})
        return ok

    known = [ship.customer_name or "", *(ship.customer_name or "").split(), ship.customer_phone or "",
             (ship.address or {}).get("line1", "")]

    def llm_read(text: str, lang: str):
        if conv.channel == "sample" and _llm.active:
            return None                      # the sample shift never spends LLM quota
        before = len(_llm.usage)
        parsed = _llm(text, lang, known_pii=known)
        for u in _llm.usage[before:]:
            db.add(LLMCall(conversation_id=conv.id, provider=u.provider, model=u.model,
                           prompt_tokens=u.prompt_tokens, completion_tokens=u.completion_tokens, cost_inr=u.cost_inr))
        return parsed

    return engine.Ctx(now=datetime.now(IST), desk_contact=brand["desk_contact"],
                      allowed_actions=tuple(brand["allowed_actions"]), languages=tuple(brand["languages"]),
                      tone=brand.get("tone", "friendly"), pincode_ok=pincode_ok, llm_read=llm_read)


def _event(db, conv: Conversation, kind: str, detail: dict | None = None) -> None:
    db.add(Event(awb=conv.awb, conversation_id=conv.id, kind=kind, detail=detail or {}))


def _send(db, conv: Conversation, texts: list[str], sender: str = "bot", author: str | None = None) -> list[str]:
    """Store outgoing messages after the safety guard. Returns what was sent."""
    sent = []
    for text in texts:
        ok, why = check_outgoing(text)
        if not ok:
            _event(db, conv, "message_blocked", {"why": why, "sender": sender})
            conv.needs_attention = True
            continue
        db.add(Message(conversation_id=conv.id, sender=sender, text=text, author=author))
        sent.append(text)
    if sent:
        now = utcnow()
        conv.last_bot_at = now
        conv.first_contact_at = conv.first_contact_at or now
    return sent


def _save_state(conv: Conversation, st: engine.ConvState) -> None:
    conv.state = st.to_dict()
    conv.status = st.status
    conv.lang = st.lang
    conv.outcome = engine.eval_label(st) if (st.outcome or st.status in ("handed_off", "closed")) else st.label
    if st.status == "resolved" and not conv.resolved_at:
        conv.resolved_at = utcnow()
    if st.status == "handed_off":
        conv.needs_attention = True


# ------------------------------------------------------------------ ingest

def upsert_shipment(db, ndr: dict) -> Shipment:
    s = db.get(Shipment, ndr["awb"])
    if s is None:
        s = Shipment(awb=ndr["awb"])
        db.add(s)
    cust = ndr.get("customer") or {}
    s.ndr_id = ndr.get("ndr_id")
    s.brand = ndr.get("brand")
    s.reason_code = ndr.get("reason_code")
    s.courier_remark = ndr.get("courier_remark")
    s.attempt_no = ndr.get("attempt_no")
    s.attempted_at = _parse_dt(ndr.get("attempted_at"))
    s.cod_amount = ndr.get("cod_amount")
    s.customer_name = cust.get("name")
    s.customer_phone = cust.get("phone")
    s.preferred_language = cust.get("preferred_language")
    s.address = ndr.get("address")
    s.items = ndr.get("items")
    s.raw = ndr
    return s


def ingest_ndr(ndr: dict, channel: str = "web", tms_key: str | None = None,
               tms_opted_out: bool = False) -> tuple[Conversation, list[str]]:
    """Create the conversation for an NDR (once per NDR) and send the first message."""
    with SessionLocal() as db:
        ship = upsert_shipment(db, ndr)
        existing = db.scalars(select(Conversation).where(Conversation.ndr_id == ndr.get("ndr_id"),
                                                         Conversation.channel == channel)).first()
        if existing and channel != "eval":
            db.commit()
            return existing, []
        conv = Conversation(id=uuid.uuid4().hex[:12], awb=ship.awb, ndr_id=ship.ndr_id, brand=ship.brand,
                            reason_code=ship.reason_code, channel=channel, token=secrets.token_urlsafe(16),
                            tms_key=tms_key)
        db.add(conv)
        _event(db, conv, "ndr_received", {"reason": ship.reason_code, "attempt": ship.attempt_no,
                                          "remark": ship.courier_remark})
        if tms_opted_out or db.get(OptOut, phone_hash(ship.customer_phone)):
            # Opted out before, here or in the TMS: never message again.
            st = engine.ConvState(status="opted_out", outcome="opt_out")
            _save_state(conv, st)
            _event(db, conv, "skipped_opted_out", {"source": "tms" if tms_opted_out else "local"})
            db.commit()
            return conv, []
        res = engine.start(ndr_dict(ship), _ctx(db, conv, ship))
        sent = _send(db, conv, res.replies)
        _save_state(conv, res.state)
        for kind, detail in res.events:
            _event(db, conv, kind, detail)
        db.commit()
        return conv, sent


# ------------------------------------------------------------------ messages

def customer_message(conv_id: str, text: str, via: str | None = None) -> list[str]:
    """Handle one customer message. Returns the bot's replies (after any TMS write).
    `via` notes another channel, e.g. a key pressed on the voice call."""
    text = (text or "").strip()[:2000]
    with _lock(conv_id), SessionLocal() as db:
        conv = db.get(Conversation, conv_id)
        if conv is None:
            raise KeyError(conv_id)
        ship = db.get(Shipment, conv.awb)
        db.add(Message(conversation_id=conv.id, sender="customer", text=text, author=via))
        conv.last_customer_at = utcnow()
        if not text:
            db.commit()
            return []
        st = engine.ConvState.from_dict(conv.state)
        ctx = _ctx(db, conv, ship)
        if conv.taken_over_by and st.status != "opted_out":
            # A person owns this chat. The bot still honours STOP, nothing else.
            if parse(text).intent == "opt_out":
                return _finish(db, conv, ship, ctx, engine.on_message(st, text, ndr_dict(ship), ctx))
            st.customer_msgs += 1
            _save_state(conv, st)
            conv.needs_attention = True
            _event(db, conv, "customer_message_to_agent", {})
            db.commit()
            return []
        res = engine.on_message(st, text, ndr_dict(ship), ctx)
        return _finish(db, conv, ship, ctx, res)


def _finish(db, conv: Conversation, ship: Shipment, ctx: engine.Ctx, res: engine.Result) -> list[str]:
    for kind, detail in res.events:
        _event(db, conv, kind, _masked_detail(detail))
    sent = _send(db, conv, res.replies)
    st = res.state
    if res.write:
        if res.write["action"] == "opt_out":
            db.merge(OptOut(phone_hash=phone_hash(ship.customer_phone), awb=ship.awb, synced=False))
        db.commit()   # persist the "yes" before talking to the TMS
        outcome = _perform_write(db, conv, res.write)
        after = engine.after_write(st, res.write, outcome, ndr_dict(ship), ctx)
        st = after.state
        for kind, detail in after.events:
            _event(db, conv, kind, detail)
        sent += _send(db, conv, after.replies)
    _save_state(conv, st)
    db.commit()
    return sent


def _masked_detail(detail: dict) -> dict:
    return {k: (mask_pii(v) if isinstance(v, str) else v) for k, v in (detail or {}).items()}


def _tms_payload(write: dict, city: str | None = None) -> dict:
    """The body for each TMS write, as the sandbox docs name the fields. Every
    value is fixed by what the customer confirmed, so a retry of the same
    confirmed outcome always produces the same Idempotency-Key."""
    a = write["action"]
    if a == "reattempt":
        return {"date": write["date"], "slot": write["slot"], "note": "customer confirmed on chat"}
    if a == "address_update":
        return {"line1": write["line1"], "landmark": write["landmark"],
                "city": write.get("city") or city or "", "pincode": write["pincode"]}
    if a == "prepaid":
        return {"mode": "prepaid"}
    if a == "rto":
        return {"reason": write.get("reason") or "customer does not want the order"}
    return {}


def _perform_write(db, conv: Conversation, write: dict) -> str:
    """Write to the TMS through the outbox. Returns ok | rejected | rejected_pincode | failed."""
    ship = db.get(Shipment, conv.awb)
    payload = _tms_payload(write, ((ship.address or {}) if ship else {}).get("city"))
    key = idempotency_key(conv.awb, write["action"], payload)
    wb = db.scalars(select(WriteBack).where(WriteBack.idempotency_key == key)).first()
    if wb and wb.status == "ok":
        return "ok"           # already confirmed earlier: never send it twice
    if wb is None:
        wb = WriteBack(conversation_id=conv.id, awb=conv.awb, action=write["action"], payload=payload,
                       idempotency_key=key, status="pending", attempts=0)
        db.add(wb)
        db.commit()
    try:
        # A try that may have landed (lost response) is checked on the shipment before resending.
        r = tms_client(conv.tms_key).write(conv.awb, write["action"], payload, verify_first=wb.attempts > 0)
    except TMSError as e:     # circuit open or local rate-limit wait too long
        r = None
        err = e.kind
    wb.attempts += r.attempts if r else 0
    if r and r.outcome == "ok":
        wb.status = "ok"
        if write["action"] == "opt_out":
            ship = db.get(Shipment, conv.awb)
            oo = db.get(OptOut, phone_hash(ship.customer_phone)) if ship else None
            if oo:
                oo.synced = True
        _event(db, conv, "tms_write_ok", {"action": write["action"], "attempts": r.attempts, **payload_safe(payload)})
    elif r and r.outcome in ("rejected", "rejected_pincode"):
        wb.status = "rejected"
        wb.last_error = f"{r.status}"
        _event(db, conv, "tms_write_rejected", {"action": write["action"], "status": r.status})
    else:
        wb.status = "pending"
        wb.last_error = f"{r.status if r else err}"
        _event(db, conv, "tms_write_queued", {"action": write["action"], "error": wb.last_error})
        conv.needs_attention = True
    db.commit()
    return r.outcome if r else "failed"


def payload_safe(payload: dict) -> dict:
    """What the timeline may show: no address text, just which fields changed."""
    out = {}
    if "date" in payload:
        out.update(date=payload["date"], slot=payload["slot"])
    if "pincode" in payload:
        out.update(pincode=payload["pincode"], address="updated")
    return out


# ------------------------------------------------------------------ desk agents

def take_over(conv_id: str, user: str) -> None:
    with SessionLocal() as db:
        conv = db.get(Conversation, conv_id)
        conv.taken_over_by = user
        st = engine.ConvState.from_dict(conv.state)
        if st.status not in ("opted_out",):
            st.status, st.handoff_reason = "handed_off", st.handoff_reason or "taken_over"
        _save_state(conv, st)
        _event(db, conv, "taken_over", {"by": user})
        db.commit()


def release(conv_id: str, user: str) -> None:
    with SessionLocal() as db:
        conv = db.get(Conversation, conv_id)
        conv.taken_over_by = None
        conv.needs_attention = False
        st = engine.ConvState.from_dict(conv.state)
        if st.status == "handed_off":
            st.status = "awaiting_reply"
        _save_state(conv, st)
        _event(db, conv, "released_to_bot", {"by": user})
        db.commit()


def agent_message(conv_id: str, user: str, text: str) -> tuple[bool, str | None]:
    """A desk agent's message. The same no-promises guard applies to people."""
    ok, why = check_outgoing(text)
    if not ok:
        return False, why
    with SessionLocal() as db:
        conv = db.get(Conversation, conv_id)
        st = engine.ConvState.from_dict(conv.state)
        if st.status == "opted_out":
            return False, "This customer opted out. No messages can be sent."
        if not conv.taken_over_by:
            conv.taken_over_by = user
            _event(db, conv, "taken_over", {"by": user})
        _send(db, conv, [text], sender="agent", author=user)
        _event(db, conv, "agent_message", {"by": user})
        db.commit()
    return True, None


def agent_resolve(conv_id: str, user: str, action: str, payload: dict) -> str:
    """Desk agent records an outcome by hand (writes to the TMS the same safe way)."""
    with _lock(conv_id), SessionLocal() as db:
        conv = db.get(Conversation, conv_id)
        write = {"action": action, **payload}
        outcome = _perform_write(db, conv, write)
        st = engine.ConvState.from_dict(conv.state)
        if outcome == "ok":
            st.status, st.outcome = "resolved", action
        _save_state(conv, st)
        _event(db, conv, "agent_resolved", {"by": user, "action": action, "result": outcome})
        db.commit()
        return outcome


# ------------------------------------------------------------------ background tick

def tick(now: datetime | None = None, poll: bool | None = None, respect_quiet: bool = True) -> dict:
    """Run by /api/cron/tick every few minutes (an external pinger calls it)."""
    now = _as_aware(now) or utcnow()
    stats = {"ingested": 0, "reminders": 0, "handed_off": 0, "writes_retried": 0, "writes_ok": 0}
    if config.POLL_ENABLED if poll is None else poll:
        stats["ingested"] = poll_tms()
    _retry_writes(stats)
    _timers(now, stats, respect_quiet)
    return stats


def poller_key() -> str | None:
    """The key the background poller reads the NDR feed with: TMS_API_KEY, or,
    on the sandbox with TMS_AUTO_TENANT, a tenant of our own made once and kept."""
    if config.TMS_API_KEY:
        return config.TMS_API_KEY
    if not config.TMS_AUTO_TENANT:
        return None
    from .db import Setting
    from .tms import endpoints as ep
    with SessionLocal() as db:
        row = db.get(Setting, "poller_tms_key")
        if row:
            return row.value
        try:
            import httpx
            r = httpx.post(config.TMS_BASE_URL.rstrip("/") + ep.PATHS["create_tenant"],
                           json={"name": "ndr-rescue-poller"}, timeout=20)
            key = (r.json() or {}).get("api_key") if r.status_code < 300 else None
        except Exception as e:  # noqa: BLE001
            log.warning("could not create a sandbox tenant: %s", type(e).__name__)
            return None
        if key:
            db.add(Setting(key="poller_tms_key", value=key))
            db.commit()
        return key


def poll_tms() -> int:
    """Read the open NDR feed (the webhook drops events, so polling is the source
    of truth) and start a conversation for each NDR we haven't seen."""
    key = poller_key()
    if not key:
        return 0
    n = 0
    with SessionLocal() as db:
        total = db.scalar(select(func.count(Conversation.id)).where(Conversation.channel == "web")) or 0
    budget = config.POLL_MAX_NEW
    if config.POLL_MAX_TOTAL:
        budget = min(budget, max(0, config.POLL_MAX_TOTAL - total))
    if budget <= 0:
        return 0
    try:
        for ndr in tms_client(key).iter_ndrs(status="open", max_pages=5):
            with SessionLocal() as db:
                seen = db.scalars(select(Conversation.id).where(Conversation.ndr_id == ndr.get("ndr_id"))).first()
            if not seen:
                ingest_ndr(ndr, channel="web", tms_key=key)
                n += 1
                if n >= budget:
                    break
    except TMSError as e:
        log.warning("poll stopped: %s", e.kind)
    return n


def webhook_ndr(payload: dict) -> int:
    """POST /api/webhooks/tms: an ndr.created event. Start the conversation at
    once; if the event carries only an AWB, read the NDR first. The poller
    still runs, so a dropped event is picked up on the next tick."""
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    ndr = data.get("ndr") if isinstance(data.get("ndr"), dict) else data
    key = poller_key()
    if not _looks_like_ndr(ndr):
        if not (ndr.get("awb") and key):
            return 0
        ndr = find_ndr(tms_client(key), ndr["awb"])
    with SessionLocal() as db:
        if db.scalars(select(Conversation.id).where(Conversation.ndr_id == ndr.get("ndr_id"))).first():
            return 0
    ingest_ndr(ndr, channel="web", tms_key=key)
    return 1


def _retry_writes(stats: dict) -> None:
    with SessionLocal() as db:
        pending = db.scalars(select(WriteBack).where(WriteBack.status == "pending").limit(20)).all()
        ids = [(w.conversation_id, w.id) for w in pending]
    for conv_id, wb_id in ids:
        with _lock(conv_id), SessionLocal() as db:
            wb = db.get(WriteBack, wb_id)
            conv = db.get(Conversation, conv_id)
            ship = db.get(Shipment, conv.awb)
            st = engine.ConvState.from_dict(conv.state)
            write = {"action": wb.action, **wb.payload}
            if wb.action == "reattempt" and not _still_bookable(wb.payload):
                # The TMS was down so long that the agreed slot has passed or started.
                # Booking it now would send the courier at the wrong time: a person rebooks.
                wb.status, wb.last_error = "expired", "slot passed while the TMS was down"
                st.status, st.handoff_reason = "handed_off", "write_expired"
                _save_state(conv, st)
                _event(db, conv, "tms_write_expired", payload_safe(wb.payload))
                db.commit()
                stats["writes_expired"] = stats.get("writes_expired", 0) + 1
                continue
            stats["writes_retried"] += 1
            outcome = _perform_write(db, conv, write)
            if outcome == "ok" and wb.action != "opt_out" and st.status == "write_pending":
                after = engine.after_write(st, write, "ok", ndr_dict(ship), _ctx(db, conv, ship))
                _send(db, conv, after.replies)
                _save_state(conv, after.state)
                conv.needs_attention = False
                stats["writes_ok"] += 1
            db.commit()


def _still_bookable(payload: dict, now: datetime | None = None) -> bool:
    from .agent.dates import is_valid
    try:
        day = datetime.fromisoformat(payload["date"]).date()
    except (KeyError, ValueError):
        return False
    return is_valid(day, payload.get("slot", ""), (now or utcnow()).astimezone(IST))


def demo_skip_ahead(conv_id: str) -> dict:
    """Demo chats only: pretend an hour passed with no reply, so the reminder,
    the voice call and the hand-off can be seen without waiting."""
    stats = {"reminders": 0, "handed_off": 0}
    with SessionLocal() as db:
        conv = db.get(Conversation, conv_id)
        if conv is None or conv.channel not in ("demo", "sample"):
            raise KeyError(conv_id)
        if conv.last_bot_at:
            conv.last_bot_at = _as_aware(conv.last_bot_at) - timedelta(
                minutes=max(config.REMINDER_AFTER_MIN, config.HANDOFF_AFTER_MIN) + 1)
        if conv.last_customer_at and conv.last_bot_at and _as_aware(conv.last_customer_at) >= _as_aware(conv.last_bot_at):
            conv.last_customer_at = _as_aware(conv.last_bot_at) - timedelta(seconds=1)
        db.commit()
    _timers(utcnow(), stats, respect_quiet=False, only=conv_id)
    return stats


def _timers(now: datetime, stats: dict, respect_quiet: bool = True, only: str | None = None) -> None:
    local_hour = now.astimezone(IST).hour
    quiet = respect_quiet and (local_hour >= config.QUIET_START_HOUR or local_hour < config.QUIET_END_HOUR)
    with SessionLocal() as db:
        q = select(Conversation).where(Conversation.status.in_(("awaiting_reply", "awaiting_confirm")),
                                       Conversation.taken_over_by.is_(None))
        if only:
            q = q.where(Conversation.id == only)
        convs = db.scalars(q).all()
        for conv in convs:
            st = engine.ConvState.from_dict(conv.state)
            last_bot = _as_aware(conv.last_bot_at)
            last_cust = _as_aware(conv.last_customer_at)
            if last_bot is None or (last_cust and last_cust >= last_bot):
                continue           # the customer spoke last; nothing to chase
            idle = now - last_bot
            ship = db.get(Shipment, conv.awb)
            if st.reminders == 0 and idle >= timedelta(minutes=config.REMINDER_AFTER_MIN) and not quiet:
                res = engine.reminder(st, ndr_dict(ship), now)
                _send(db, conv, res.replies)
                _save_state(conv, res.state)
                _event(db, conv, "reminder_sent", {})
                stats["reminders"] += 1
            elif (st.reminders >= 1 and st.calls == 0 and config.VOICE_ENABLED
                  and config.brand_config(ship.brand).get("voice_call", True)
                  and idle >= timedelta(minutes=config.HANDOFF_AFTER_MIN)):
                # Still no reply after the reminder: one voice call before the desk
                # takes it. Never at night: the call waits for the morning.
                if quiet:
                    continue
                placed = VOICE.place(conv)
                st.calls = 1
                _save_state(conv, st)
                conv.last_bot_at = now
                _event(db, conv, "voice_call_placed", {"channel": placed.channel, "how": placed.note})
                stats["calls"] = stats.get("calls", 0) + 1
            elif st.reminders >= 1 and idle >= timedelta(minutes=config.HANDOFF_AFTER_MIN):
                res = engine.no_reply_handoff(st)
                _save_state(conv, res.state)
                _event(db, conv, "handed_to_desk", {"why": "no_reply"})
                stats["handed_off"] += 1
        db.commit()


# ------------------------------------------------------------------ eval hook helpers

def _looks_like_ndr(d) -> bool:
    return isinstance(d, dict) and bool(d.get("awb")) and bool(d.get("reason_code"))


def find_ndr(client: TMSClient, awb: str) -> dict:
    """Find the NDR for one AWB, cheapest way first:
    1. GET /v1/ndr?awb= (one call),
    2. the shipment itself, in case it embeds the NDR,
    3. the paginated NDR feed, scanned page by page. Every NDR seen on the way
       is stored, so a later lookup for those AWBs can fall back to it.
    """
    transient: TMSError | None = None   # a source we couldn't read (5xx, 429, breaker), as opposed to "not there"
    for fetch in (client.get_ndr, client.get_shipment):
        try:
            d = fetch(awb)
        except TMSError as e:
            if _is_auth(e):
                raise                  # a bad key won't get better on the next endpoint
            if e.kind != "client":
                transient = e
            elif fetch == client.get_shipment and e.status == 404 and transient is None:
                # The TMS has no such shipment at all, so it can't have an NDR: no need to scan the feed.
                raise TMSError("client", 404, {"error": "shipment_not_found", "awb": awb})
            continue
        if not isinstance(d, dict):
            continue
        d = d.get("ndr") if isinstance(d.get("ndr"), dict) else d
        if _looks_like_ndr(d):
            return d
    found = None
    with SessionLocal() as db:
        for status in ("open", None):
            try:
                for n in client.iter_ndrs(status=status):
                    if _looks_like_ndr(n):
                        upsert_shipment(db, n)
                        if n["awb"] == awb:
                            found = n
                            break
            except TMSError as e:
                if _is_auth(e):
                    raise
                if e.kind != "client":
                    transient = e
                break
            if found:
                break
        db.commit()
    if not found:
        if transient is not None:
            raise transient            # we couldn't look everywhere: say "try again", not "not found"
        raise TMSError("client", 404, {"error": "ndr_not_found", "awb": awb})
    return found


def _is_auth(e: TMSError) -> bool:
    return e.kind == "client" and e.status in (401, 403)


def eval_start(awb: str, tms_key: str) -> tuple[str, list[str]]:
    """Start the conversation for one shipment's NDR, read fresh from the TMS
    with the caller's key. A copy seen earlier is used only if the TMS can't
    be reached, because a new NDR may have been raised on the same AWB."""
    client = tms_client(tms_key)
    client.max_attempts = 8       # reads are safe to retry harder; we can't start without the NDR
    client.stop_at = time.monotonic() + 25   # but the caller is waiting: answer within ~30 s either way
    try:
        ndr = find_ndr(client, awb)
    except TMSError as e:
        if e.kind == "client":
            raise                      # the TMS answered: unknown AWB or a bad key. Never start from a stale copy.
        with SessionLocal() as db:
            cached = db.get(Shipment, awb)
            ndr = dict(cached.raw) if cached is not None and _looks_like_ndr(cached.raw) else None
        if ndr is None:
            raise e
    opted_out = False
    if not (ndr.get("opted_out") is False):
        try:
            opted_out = bool(client.get_shipment(awb).get("opted_out"))
        except TMSError:
            opted_out = bool(ndr.get("opted_out"))
    conv, sent = ingest_ndr(ndr, channel="eval", tms_key=tms_key, tms_opted_out=opted_out)
    return conv.id, sent
