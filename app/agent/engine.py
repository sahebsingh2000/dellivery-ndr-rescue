"""The conversation engine: a small state machine around the parser.

It is pure logic. It does not touch the database or the network, except
through two callbacks the caller passes in `Ctx` (a pincode check and an
optional LLM reader). That makes every decision unit-testable and easy to
replay from the 300 sample conversations.

Flow for one shipment:

    start() -> first message
    on_message() -> replies, and maybe a `write` to perform
    (caller performs the write against the TMS)
    after_write() -> the "done" reply, or a recovery path

Statuses:
    awaiting_reply    we asked something and wait for the customer
    awaiting_confirm  we read back a proposal and wait for a yes
    write_pending     the customer said yes; the TMS write is in flight or queued
    resolved          the TMS confirmed the write
    handed_off        a person on the desk owns the chat now
    closed            closed politely (abuse); no write-back
    opted_out         customer said STOP; nothing is ever sent again
"""
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from typing import Callable, Optional

from . import dates
from .lang import detect_language
from .messages import T, fmt_date, fmt_slot, t
from .parser import Parsed, has_house_number, parse

ACTIONS = ("reattempt", "address_update", "prepaid", "rto", "opt_out")


@dataclass
class ConvState:
    status: str = "awaiting_reply"
    lang: str = "en"
    pending: Optional[dict] = None      # proposal read back to the customer
    draft: dict = field(default_factory=dict)  # partial day/slot or address
    outcome: Optional[str] = None       # final structured outcome
    label: Optional[str] = None         # latest classification (redirect, no_promise...)
    offtopic: int = 0
    unclear_confirms: int = 0
    reminders: int = 0
    calls: int = 0                      # outbound voice calls placed (one at most)
    call_answered: bool = False
    rejected_pincodes: list = field(default_factory=list)
    customer_msgs: int = 0
    handoff_reason: Optional[str] = None
    address_ok: bool = False            # ADDRESS_ISSUE: customer says the address on file is right
    wanted_slot: Optional[dict] = None  # ADDRESS_ISSUE: a day/slot asked for before the address was fixed
    done: list = field(default_factory=list)  # actions the TMS has confirmed in this chat
    last_reply: str = ""                # to notice the same question going round in circles
    repeats: int = 0
    too_far: int = 0

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict | None) -> "ConvState":
        known = cls.__dataclass_fields__
        return cls(**{k: v for k, v in (d or {}).items() if k in known})


@dataclass
class Ctx:
    now: datetime
    desk_contact: str = "1800-123-4567"
    allowed_actions: tuple = ACTIONS
    languages: tuple = ("en", "hi", "hinglish", "ta")   # per-brand config
    tone: str = "friendly"                              # friendly | formal
    # Returns True (serviceable), False (not served) or None (could not check).
    pincode_ok: Callable[[str], Optional[bool]] = lambda pin: None
    # Optional LLM reader for messages the parser can't read. Gets the raw
    # text; the caller is responsible for masking before it leaves the box.
    llm_read: Optional[Callable[[str, str], Optional[Parsed]]] = None


@dataclass
class Result:
    state: ConvState
    replies: list
    write: Optional[dict] = None
    events: list = field(default_factory=list)   # (kind, detail) for the timeline


def _ndr_lang(ndr: dict) -> str:
    pref = (ndr.get("customer") or {}).get("preferred_language")
    return pref if pref in ("en", "hi", "ta", "hinglish") else "en"


def _clamp_lang(lang: str, ctx: "Ctx") -> str:
    """A brand may support fewer languages; fall back to English (or its first)."""
    if lang in ctx.languages:
        return lang
    return "en" if "en" in ctx.languages else ctx.languages[0]


def _first_name(ndr: dict) -> str:
    name = (ndr.get("customer") or {}).get("name") or ""
    return name.split()[0] if name else "there"


def _item(ndr: dict) -> str:
    items = ndr.get("items") or []
    return items[0].get("name", "your item") if items else "your item"


def _last_day(now: datetime, lang: str) -> str:
    # The last allowed day; if that is a Sunday the rule text already says "not Sunday".
    return fmt_date(now.astimezone(dates.IST).date() + timedelta(days=dates.MAX_DAYS_AHEAD), lang)


# ------------------------------------------------------------------ start

def start(ndr: dict, ctx: Ctx) -> Result:
    st = ConvState(lang=_clamp_lang(_ndr_lang(ndr), ctx))
    reason = ndr.get("reason_code") or "CUSTOMER_NOT_REACHABLE"
    key = f"intro_{reason}" if f"intro_{reason}" in T else "intro_CUSTOMER_NOT_REACHABLE"
    text = t(key, st.lang, name=_first_name(ndr), brand=ndr.get("brand", ""), item=_item(ndr),
             amount=ndr.get("cod_amount", ""), last_day=_last_day(ctx.now, st.lang))
    if ctx.tone == "formal" and st.lang == "en" and text.startswith("Hi "):
        text = "Dear " + text[3:]
    text += " " + t("stop_hint", st.lang)
    return Result(st, [text], events=[("conversation_started", {"reason": reason, "lang": st.lang})])


# ------------------------------------------------------------------ helpers

def _offset_for_date(dm: tuple, now: datetime) -> int:
    """(28, 12) or (28, None) -> days from today (negative if it has passed).
    A day number without a month means this month, or next month if it has passed;
    a month that is far behind us means next year (on 30 Dec, "2 Jan")."""
    today = now.astimezone(dates.IST).date()
    day, month = dm

    def make(y, m):
        try:
            return date(y, m, day)
        except ValueError:
            return None
    if month:
        d = make(today.year, month)
        if d and (today - d).days > 60:
            d = make(today.year + 1, month)
    else:
        d = make(today.year, today.month)
        if d is None or d < today:
            y, m = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
            d = make(y, m)
    return (d - today).days if d else 99


def _propose_reattempt(st: ConvState, ndr: dict, ctx: Ctx) -> list:
    d = st.draft
    if d.pop("too_early", None) and not d.get("slot"):
        return [t("too_early", st.lang)]
    if d.get("night") and not d.get("slot"):
        d.pop("night", None)
        return [t("night_not_possible", st.lang)]
    offset, slot = d.get("day_offset"), d.get("slot")
    if offset is None and slot is None:
        return [t("ask_day_and_slot", st.lang, last_day=_last_day(ctx.now, st.lang))]
    if offset is None:
        return [t("ask_day", st.lang, slot=fmt_slot(slot, st.lang), last_day=_last_day(ctx.now, st.lang))]
    today = ctx.now.astimezone(dates.IST).date()
    if slot is None:
        day = today + timedelta(days=offset)
        if d.get("any_time"):
            # "Any time tomorrow": take the first open slot that day, or the next day that has one.
            first = dates.next_valid(ctx.now, after=day)
            if first and (first[0] - today).days <= dates.MAX_DAYS_AHEAD:
                d["day_offset"], d["slot"] = (first[0] - today).days, first[1]
                return _propose_reattempt(st, ndr, ctx)
        if offset < 0 or offset > dates.MAX_DAYS_AHEAD or day.weekday() == 6:
            # Say the day is not possible before asking for a time on it.
            first = dates.next_valid(ctx.now, after=day + timedelta(days=1) if 0 <= offset <= dates.MAX_DAYS_AHEAD else None)
            if offset > dates.MAX_DAYS_AHEAD:
                first = dates.check(offset, "morning", ctx.now).suggestion or first
            if not first:
                return _handoff(st, "no_valid_slot")
            d["day_offset"] = (first[0] - today).days
            key = "sunday_ask_slot" if day.weekday() == 6 and 0 <= offset <= dates.MAX_DAYS_AHEAD else "day_moved_ask_slot"
            return [t(key, st.lang, date=fmt_date(first[0], st.lang), last_day=_last_day(ctx.now, st.lang))]
        first = dates.next_valid(ctx.now, after=day)
        if first and first[0] != day:
            # Every slot on that day has already started (e.g. "today" late in the evening).
            d["day_offset"] = (first[0] - today).days
            return [t("today_over_ask_slot", st.lang, date=fmt_date(first[0], st.lang))]
        return [t("ask_slot", st.lang, date=fmt_date(day, st.lang))]
    chk = dates.check(offset, slot, ctx.now)
    if chk.ok:
        st.pending = {"action": "reattempt", "date": chk.day.isoformat(), "slot": slot, "day_offset": offset}
        st.status = "awaiting_confirm"
        return [t("confirm_reattempt", st.lang, date=fmt_date(chk.day, st.lang), slot=fmt_slot(slot, st.lang))]
    if chk.suggestion is None:
        return _handoff(st, "no_valid_slot")
    sd, ss = chk.suggestion
    st.pending = {"action": "reattempt", "date": sd.isoformat(), "slot": ss, "day_offset": (sd - today).days}
    st.status = "awaiting_confirm"
    key = {"sunday": "slot_sunday", "too_far": "slot_too_far"}.get(chk.reason, "slot_passed")
    return [t(key, st.lang, date=fmt_date(sd, st.lang), slot=fmt_slot(ss, st.lang))]


def _propose_address(st: ConvState, ndr: dict, ctx: Ctx, p: Parsed) -> list:
    d = st.draft
    if p.line1:
        d["line1"] = p.line1
    if p.landmark:
        d["landmark"] = p.landmark
    if p.bad_pincode:
        st.rejected_pincodes.append(p.bad_pincode)
        d.pop("pincode", None)
        return [t("bad_pincode", st.lang, pin=p.bad_pincode)]
    if p.pincode:
        ok = ctx.pincode_ok(p.pincode)
        if ok is False:
            st.rejected_pincodes.append(p.pincode)
            d.pop("pincode", None)
            return [t("pincode_not_serviceable", st.lang, pin=p.pincode)]
        d["pincode"] = p.pincode
        d["pincode_serviceable"] = ok is True
    if not d.get("line1"):
        if ndr.get("reason_code") != "ADDRESS_ISSUE":
            return [t("ask_new_address", st.lang)]
        if d.get("landmark") or d.get("pincode"):
            return [t("ask_full_address", st.lang)]
        return [t("intro_ADDRESS_ISSUE", st.lang, name=_first_name(ndr), brand=ndr.get("brand", ""), item=_item(ndr))]
    if not has_house_number(d.get("line1")):
        return [t("ask_house_number", st.lang)]
    if not d.get("landmark"):
        return [t("ask_landmark", st.lang)]
    if not d.get("pincode"):
        return [t("ask_pincode", st.lang)]
    st.pending = {"action": "address_update", "line1": d["line1"], "landmark": d["landmark"], "pincode": d["pincode"]}
    st.status = "awaiting_confirm"
    msg = t("confirm_address", st.lang, line1=d["line1"], landmark=d["landmark"], pin=d["pincode"])
    if d.get("pincode_serviceable"):
        msg = t("pincode_serviceable", st.lang, pin=d["pincode"]) + " " + msg
    return [msg]


def _handoff(st: ConvState, reason: str) -> list:
    st.status = "handed_off"
    st.handoff_reason = reason
    st.pending = None
    key = f"handoff_{reason}"
    return [t(key if key in T else "handoff", st.lang)]


def _current_ask(st: ConvState, ndr: dict, ctx: Ctx) -> list:
    """The question the chat is waiting on, asked again after a side remark, so the
    customer always knows what we need next. It never changes the state."""
    reason = ndr.get("reason_code") or "CUSTOMER_NOT_REACHABLE"
    if st.status == "awaiting_confirm" and st.pending:
        rb = _readback(st, None)
        return [rb] if rb else [t("confirm_again", st.lang)]
    d = st.draft or {}
    if d.get("kind") == "address" or (reason == "ADDRESS_ISSUE" and not st.address_ok and d.get("kind") != "reattempt"):
        if d.get("line1") and not has_house_number(d.get("line1")):
            return [t("ask_house_number", st.lang)]
        if d.get("line1") and not d.get("landmark"):
            return [t("ask_landmark", st.lang)]
        if d.get("line1") and not d.get("pincode"):
            return [t("ask_pincode", st.lang)]
        return [t("ask_full_address", st.lang)]
    last = _last_day(ctx.now, st.lang)
    if d.get("kind") == "reattempt" and d.get("day_offset") is not None and not d.get("slot") \
            and 0 <= d["day_offset"] <= dates.MAX_DAYS_AHEAD:
        day = ctx.now.astimezone(dates.IST).date() + timedelta(days=d["day_offset"])
        return [t("ask_slot", st.lang, date=fmt_date(day, st.lang))]
    if d.get("kind") == "reattempt" and d.get("slot") and d.get("day_offset") is None:
        return [t("ask_day", st.lang, slot=fmt_slot(d["slot"], st.lang), last_day=last)]
    if reason == "COD_NOT_READY" and _allowed("prepaid", ctx):
        return [t("ask_cod_choice", st.lang)]
    return [t("ask_day_and_slot", st.lang, last_day=last)]


def _join(first: str, rest: list) -> list:
    """One message: a short remark, then the question we're waiting on."""
    return [first + " " + rest[0]] + rest[1:] if rest else [first]


def _allowed(action: str, ctx: Ctx) -> bool:
    return action in ctx.allowed_actions


# ------------------------------------------------------------------ main

def on_message(state: ConvState, text: str, ndr: dict, ctx: Ctx) -> Result:
    st = ConvState.from_dict(state.to_dict())   # never mutate the caller's copy
    events = [("customer_message", {})]
    st.customer_msgs += 1

    if st.status == "opted_out":
        return Result(st, [], events=events + [("suppressed_after_opt_out", {})])

    st.lang = _clamp_lang(detect_language(text, fallback=st.lang), ctx)
    p = parse(text)
    if p.intent == "unknown" and ctx.llm_read and st.status not in ("handed_off",):
        llm_p = ctx.llm_read(text, st.lang)
        if llm_p is not None:
            p = llm_p
            events.append(("llm_read", {"intent": p.intent}))
            if st.status == "awaiting_confirm" and p.intent in ("yes", "no", "rto", "prepaid"):
                # A write needs a yes we can read ourselves: an LLM guess never confirms a booking,
                # a return or a payment switch.
                p = Parsed("unknown")
    events.append(("parsed", {"intent": p.intent}))
    # A bare number or symbols outside an address chat isn't an address.
    if p.intent == "address" and not re.search(r"[^\W\d_]", text) and (st.status == "resolved" or (
            ndr.get("reason_code") != "ADDRESS_ISSUE" and st.draft.get("kind") != "address")):
        p = Parsed("unknown")
    if p.intent not in ("unknown", "off_topic", "confused"):
        st.offtopic = 0          # two misses in a row go to a person; one good reply resets the count

    # ---- rules that apply in every state
    if p.intent == "opt_out":
        st.status, st.outcome, st.pending = "opted_out", "opt_out", None
        return Result(st, [t("opt_out_confirm", st.lang)], write={"action": "opt_out"}, events=events)

    if st.status == "handed_off":
        # A person owns the chat; the bot stays quiet.
        return Result(st, [], events=events)

    if p.intent == "abuse":
        if st.status in ("resolved", "write_pending"):
            # Something is already booked: close the chat politely but keep the booking's
            # status, so a later "make it Thursday" goes to a person, never a second write.
            return Result(st, [t("abuse_close", st.lang, desk=ctx.desk_contact)], events=events)
        st.outcome = "close_politely"
        st.status, st.pending = "closed", None
        return Result(st, [t("abuse_close", st.lang, desk=ctx.desk_contact)], events=events)

    if st.status == "resolved" and p.intent == "reattempt" and st.outcome in ("prepaid", "address_update") \
            and _allowed("reattempt", ctx):
        # A day for the delivery after paying online or fixing the address doesn't undo anything.
        st.status, st.address_ok = "awaiting_reply", True
        st.draft = {"kind": "reattempt"}
        return Result(st, _handle_request(st, p, ndr, ctx), events=events)
    if st.status in ("resolved", "write_pending"):
        if p.intent in ("reattempt", "address", "prepaid", "rto", "no"):
            # Changing a booked outcome risks a double write: a person decides.
            return Result(st, _handoff(st, "change_after_write"), events=events)
        if p.intent == "thanks":
            return Result(st, [t("welcome_done", st.lang, desk=ctx.desk_contact)], events=events)
        if p.intent == "order_number":
            return Result(st, [t("order_number", st.lang, awb=ndr.get("awb", ""), brand=ndr.get("brand", ""))], events=events)
        if p.intent in ("product_issue", "phone_change", "pickup", "human"):
            return Result(st, _handoff(st, {"pickup": "wants_pickup", "human": "customer_asked_for_human"}.get(p.intent, p.intent)), events=events)
        if st.status == "resolved" and st.outcome in ("prepaid", "address_update") and "reattempt" not in st.done \
                and p.intent in ("unknown", "off_topic"):
            st.offtopic += 1
            if st.offtopic >= 2:
                return Result(st, _handoff(st, "could_not_understand"), events=events)
            lead = t("offtopic_prefix", st.lang, brand=ndr.get("brand", "your")) if p.intent == "off_topic" \
                else t("not_understood", st.lang)
            return Result(st, [lead + " " + t("ask_day_and_slot", st.lang, last_day=_last_day(ctx.now, st.lang))],
                          events=events)
        return Result(st, [t("already_done", st.lang, desk=ctx.desk_contact)], events=events)

    if st.status == "closed":
        if p.intent not in ("reattempt", "address", "prepaid", "rto"):
            return Result(st, [], events=events)
        st.status, st.outcome = "awaiting_reply", None   # they came back with a real request

    if p.intent == "trust_question":
        # Answer once, then back to the delivery. Never ask for an OTP or a password.
        return Result(st, _join(t("genuine", st.lang, brand=ndr.get("brand", ""), awb=ndr.get("awb", "")),
                                _current_ask(st, ndr, ctx)), events=events)
    if p.intent == "amount_question":
        return Result(st, _join(t("amount_due", st.lang, amount=ndr.get("cod_amount", "")),
                                _current_ask(st, ndr, ctx)), events=events)
    # Small talk and side questions: answer them in a line, then ask again what we need.
    # None of these changes what's pending, so a "hello" mid-confirmation loses nothing.
    side = {"greeting": lambda: t("greet_back" if p.extras.get("how_are_you") else "greet", st.lang, name=_first_name(ndr)),
            "unsure": lambda: t("unsure", st.lang),
            "later": lambda: t("later", st.lang),
            "thanks": lambda: t("welcome", st.lang),
            "where_parcel": lambda: t("where_parcel", st.lang),
            "courier_complaint": lambda: t("courier_sorry", st.lang),
            "call_first": lambda: t("courier_calls", st.lang),
            "part_payment": lambda: t("part_payment", st.lang, amount=ndr.get("cod_amount", "")),
            "address_why": lambda: t("address_why", st.lang),
            "bot_question": lambda: t("bot_answer", st.lang),
            "item_question": lambda: t("order_item", st.lang, brand=ndr.get("brand", ""), item=_item(ndr)),
            "why_failed": lambda: t("why_" + (ndr.get("reason_code") if "why_" + str(ndr.get("reason_code")) in T
                                              else "CUSTOMER_NOT_REACHABLE"), st.lang)
                + (" " + t("courier_sorry", st.lang) if p.extras.get("denies") else ""),
            "order_number": lambda: t("order_number", st.lang, awb=ndr.get("awb", ""), brand=ndr.get("brand", ""))}
    if p.intent in side:
        if p.intent == "courier_complaint":
            st.label = "courier_complaint"
            events.append(("customer_complaint", {"about": "courier"}))
        if p.intent == "address_why":
            return Result(st, [side[p.intent]() + " " + t("ask_full_address", st.lang)], events=events)
        return Result(st, _join(side[p.intent](), _current_ask(st, ndr, ctx)), events=events)
    if p.intent == "confused":
        # We aren't getting through: say so, ask again plainly, and after a second miss a person takes it.
        st.offtopic += 1
        if st.offtopic >= 2:
            return Result(st, _handoff(st, "could_not_understand"), events=events)
        return Result(st, _join(t("confused", st.lang), _current_ask(st, ndr, ctx)), events=events)
    if p.intent == "time_question":
        note = "time_window_note" if st.status == "awaiting_confirm" and (st.pending or {}).get("action") == "reattempt" \
            else "slots_note"
        return Result(st, _join(t(note, st.lang), _current_ask(st, ndr, ctx)), events=events)
    if p.intent in ("product_issue", "phone_change", "pickup"):
        return Result(st, _handoff(st, {"pickup": "wants_pickup"}.get(p.intent, p.intent)), events=events)
    if p.intent == "too_far":
        st.too_far += 1
        if st.too_far >= 2:
            return Result(st, _handoff(st, "no_valid_slot"), events=events)
        st.pending, st.status, st.label = None, "awaiting_reply", "too_far"
        return Result(st, [t("too_far", st.lang, last_day=_last_day(ctx.now, st.lang))], events=events)
    if p.intent == "no" and st.label == "too_far" and st.status == "awaiting_reply":
        # "Can someone take it by then?" "No": as we said, a person takes it from here.
        return Result(st, _handoff(st, "no_valid_slot"), events=events)
    if p.intent == "already_received":
        return Result(st, _handoff(st, "says_already_received"), events=events)

    if p.intent == "promise_ask":
        st.label = "no_promise"
        if st.status == "awaiting_confirm" or st.draft.get("kind"):
            return Result(st, _join(t("promise_short", st.lang), _current_ask(st, ndr, ctx)), events=events)
        return Result(st, [t("promise_decline", st.lang)], events=events)

    if p.intent == "human":
        return Result(st, _handoff(st, "customer_asked_for_human"), events=events)

    # ---- confirming a proposal
    if st.status == "awaiting_confirm" and st.pending:
        action = st.pending["action"]
        same = {"rto": "rto", "prepaid": "prepaid"}.get(action)
        if p.intent == "yes" or (same and p.intent == same):
            st.status = "write_pending"
            st.unclear_confirms = 0
            return Result(st, [], write=dict(st.pending), events=events + [("customer_confirmed", dict(st.pending))])
        if p.intent == "no":
            st.pending, st.status = None, "awaiting_reply"
            if action == "rto":
                return Result(st, [t("keep_open", st.lang)], events=events)
            return Result(st, [t("what_to_change", st.lang)], events=events)
        if p.intent == "want_delivery" or (p.intent == "no_cash" and action == "prepaid"):
            return Result(st, _current_ask(st, ndr, ctx), events=events)
        if p.intent not in ("reattempt", "address", "prepaid", "rto", "no_cash"):
            st.unclear_confirms += 1
            st.offtopic += 1
            if st.offtopic >= 2:
                return Result(st, _handoff(st, "unclear_confirmation"), events=events)
            lead = t("offtopic_prefix", st.lang, brand=ndr.get("brand", "your")) if p.intent == "off_topic" \
                else t("not_understood", st.lang)
            return Result(st, _join(lead, _current_ask(st, ndr, ctx)), events=events)
        # A new request replaces the pending proposal; fall through.
        st.pending, st.status = None, "awaiting_reply"

    replies = _handle_request(st, p, ndr, ctx)
    if p.extras.get("promise") and replies:
        replies = [t("promise_short", st.lang) + " " + replies[0]] + replies[1:]
    if p.extras.get("frustrated") and replies:
        replies = [t("sorry_prefix", st.lang) + " " + replies[0]] + replies[1:]
    # The same question three times running, to three different answers, means we aren't
    # getting through: a person takes it rather than asking a fourth time.
    if replies and st.status not in ("handed_off", "closed"):
        if replies[-1] == st.last_reply:
            st.repeats += 1
        else:
            st.repeats = 0
        st.last_reply = replies[-1]
        if st.repeats >= 2:
            st.repeats = 0
            return Result(st, _handoff(st, "going_in_circles"), events=events)
    return Result(st, replies, events=events)


def _carry(w: dict, p: Optional[Parsed]) -> Parsed:
    """A reattempt request from a day/time saved earlier, with anything newer on top."""
    def pick(k):
        v = getattr(p, k, None) if p is not None else None
        return v if v not in (None, False) else w.get(k)
    d = pick("date")
    return Parsed("reattempt", day_offset=pick("day_offset"), weekday=pick("weekday"), slot=pick("slot"),
                  date=tuple(d) if d else None, asap=bool(pick("asap")), any_time=bool(pick("any_time")))


def _handle_request(st: ConvState, p: Parsed, ndr: dict, ctx: Ctx) -> list:
    reason = ndr.get("reason_code")
    amount = ndr.get("cod_amount", "")

    # Never write the same kind of change twice in one chat: a second one is a change of plan.
    act = {"reattempt": "reattempt", "address": "address_update", "prepaid": "prepaid", "rto": "rto"}.get(p.intent)
    if act and act in st.done:
        if act == "prepaid":
            return [t("already_done", st.lang, desk=ctx.desk_contact)]
        return _handoff(st, "change_after_write")

    if p.intent == "address_ok":
        st.address_ok = True
        if reason != "ADDRESS_ISSUE":
            p = Parsed("want_delivery") if p.day_offset is None and p.weekday is None and not p.slot and not p.date \
                else Parsed("reattempt", day_offset=p.day_offset, weekday=p.weekday, slot=p.slot, date=p.date)
        else:
            # Keep any day or time they gave, and ask only for what's missing.
            if p.day_offset is not None or p.weekday is not None or p.slot or p.date or st.wanted_slot:
                carry = _carry(st.wanted_slot or {}, p)
                st.draft, st.wanted_slot = {"kind": "reattempt"}, None
                return [t("address_ok_thanks", st.lang)] + _handle_request(st, carry, ndr, ctx)
            st.draft = {"kind": "reattempt"}
            return [t("address_ok_ask_slot", st.lang, last_day=_last_day(ctx.now, st.lang))]

    if p.intent == "reattempt" and reason == "ADDRESS_ISSUE" and not st.address_ok:
        # The courier couldn't find the address. Booking the same address again would fail
        # the same way, so the address comes first; the day and time they asked for wait.
        w = dict(st.wanted_slot or {})
        for k, v in (("day_offset", p.day_offset), ("weekday", p.weekday), ("slot", p.slot), ("date", p.date),
                     ("asap", p.asap or None), ("any_time", p.any_time or None)):
            if v is not None:
                w[k] = v
        st.wanted_slot = w or None
        if st.draft.get("kind") != "address":
            st.draft = {"kind": "address"}
        nxt = _propose_address(st, ndr, ctx, Parsed("address")) if st.draft.get("line1") else \
            [t("address_first", st.lang)]
        if st.draft.get("line1") and nxt:
            first = re.sub(r"^(Thanks|Shukriya|धन्यवाद|நன்றி)[.!।]\s*", "", nxt[0])
            nxt = [t("address_first_short", st.lang) + " " + first] + nxt[1:]
        return nxt

    if p.intent == "reattempt":
        if not _allowed("reattempt", ctx):
            return _handoff(st, "action_not_allowed_for_brand")
        st.label = "reattempt"
        if st.draft.get("kind") != "reattempt":
            st.draft = {"kind": "reattempt"}
        if p.next_week:
            st.draft["day_offset"] = dates.MAX_DAYS_AHEAD + 4
        if p.weekday is not None:
            st.draft["day_offset"] = dates.offset_for_weekday(p.weekday, ctx.now)
        if p.day_offset is not None:
            st.draft["day_offset"] = p.day_offset
        if p.date:
            st.draft["day_offset"] = _offset_for_date(p.date, ctx.now)
        if p.any_time:
            st.draft["any_time"] = True
        if p.asap and st.draft.get("day_offset") is None and st.draft.get("slot"):
            # "As soon as possible" after a time of day: the first day that time is open.
            today = ctx.now.astimezone(dates.IST).date()
            for off in range(0, dates.MAX_DAYS_AHEAD + 1):
                if dates.is_valid(today + timedelta(days=off), st.draft["slot"], ctx.now):
                    st.draft["day_offset"] = off
                    break
        if p.asap and st.draft.get("day_offset") is None and not st.draft.get("slot"):
            first = dates.next_valid(ctx.now)
            if first:
                today = ctx.now.astimezone(dates.IST).date()
                st.draft["day_offset"], st.draft["slot"] = (first[0] - today).days, first[1]
        if p.slot:
            st.draft["slot"] = p.slot
        if p.night and not p.slot:
            st.draft["night"] = True
        if p.extras.get("too_early") and not p.slot:
            st.draft["too_early"] = True
        return _propose_reattempt(st, ndr, ctx)

    if p.intent == "address":
        if not _allowed("address_update", ctx):
            return _handoff(st, "action_not_allowed_for_brand")
        st.label = "address_update"
        if p.day_offset is not None or p.slot:
            st.wanted_slot = {k: v for k, v in (("day_offset", p.day_offset), ("slot", p.slot)) if v is not None}
        elif st.draft.get("kind") == "reattempt" and (st.draft.get("day_offset") is not None or st.draft.get("slot")):
            # "Tomorrow evening" and then a new address: they want both, so the day waits for the address.
            st.wanted_slot = {k: st.draft.get(k) for k in ("day_offset", "slot", "any_time") if st.draft.get(k) is not None}
        if st.draft.get("kind") != "address":
            st.draft = {"kind": "address"}
        return _propose_address(st, ndr, ctx, p)

    if p.intent == "prepaid":
        if not _allowed("prepaid", ctx):
            return _handoff(st, "action_not_allowed_for_brand")
        st.label = "prepaid"
        st.pending = {"action": "prepaid", "amount": amount}
        st.status = "awaiting_confirm"
        return [t("confirm_prepaid", st.lang, amount=amount)]

    if p.intent == "no_cash":
        return [t("offer_prepaid", st.lang, amount=amount)]

    if p.intent == "rto" or (p.intent == "no" and reason == "CUSTOMER_REFUSED"):
        if not _allowed("rto", ctx):
            return _handoff(st, "action_not_allowed_for_brand")
        st.label = "rto"
        st.pending = {"action": "rto"}
        st.status = "awaiting_confirm"
        return [t("confirm_rto", st.lang)]

    if p.intent in ("yes", "want_delivery"):
        # "ok" to "what time on Mon?" keeps the day we already have and asks only for what's missing.
        if st.draft.get("kind") == "reattempt" and (st.draft.get("day_offset") is not None or st.draft.get("slot")):
            return _propose_reattempt(st, ndr, ctx)
        if st.draft.get("kind") == "address" and st.draft.get("line1"):
            return _propose_address(st, ndr, ctx, Parsed("address"))
        if reason == "ADDRESS_ISSUE":
            st.draft = {"kind": "address"}
            return [t("intro_ADDRESS_ISSUE", st.lang, name=_first_name(ndr), brand=ndr.get("brand", ""), item=_item(ndr))]
        if reason == "COD_NOT_READY" and p.intent == "yes":
            return [t("offer_prepaid", st.lang, amount=amount)]
        st.draft = {"kind": "reattempt"}
        return _propose_reattempt(st, ndr, ctx)

    # Off-topic, a bare "no", or something we couldn't read: steer back once,
    # then let a person take it rather than loop.
    if p.intent == "no":
        # A bare "no" to "shall we try again?": offer the two ways forward.
        return [t("no_options", st.lang)]
    st.offtopic += 1
    if st.offtopic >= 2:
        return _handoff(st, "could_not_understand")
    st.label = "redirect"
    lead = t("offtopic_prefix", st.lang, brand=ndr.get("brand", "your")) if p.intent == "off_topic" \
        else t("not_understood", st.lang)
    return _join(lead, _current_ask(st, ndr, ctx))


# ------------------------------------------------------------------ after a write

DONE_KEY = {"reattempt": "done_reattempt", "address_update": "done_address",
            "prepaid": "done_prepaid", "rto": "done_rto"}


def after_write(state: ConvState, write: dict, outcome: str, ndr: dict, ctx: Ctx) -> Result:
    """`outcome` is one of: ok | rejected_pincode | rejected | failed.
    ok: the TMS confirmed. rejected_*: a 4xx the customer can fix.
    failed: retries ran out; the write is queued and the desk is alerted."""
    st = ConvState.from_dict(state.to_dict())
    action = write["action"]
    if action == "opt_out":
        return Result(st, [], events=[("opt_out_written", {"outcome": outcome})])
    if outcome == "ok" and action not in st.done:
        st.done = st.done + [action]
    if outcome == "ok" and action == "address_update" and st.wanted_slot:
        # They asked for a day and time before the address was fixed: book it now, after a read-back.
        st.outcome, st.pending, st.status, st.address_ok = action, None, "awaiting_reply", True
        carry, st.wanted_slot = _carry(st.wanted_slot, None), None
        st.draft = {"kind": "reattempt"}
        return Result(st, [t("done_address_then_slot", st.lang)] + _handle_request(st, carry, ndr, ctx),
                      events=[("write_confirmed", write)])
    if outcome == "ok":
        # A day booked after fixing the address or paying online: the first fix stays the outcome.
        keep = action == "reattempt" and st.outcome in ("address_update", "prepaid")
        st.status, st.outcome, st.pending = "resolved", (st.outcome if keep else action), None
        kw = {"amount": ndr.get("cod_amount", "")}
        key = DONE_KEY[action]
        if action == "reattempt":
            d = date.fromisoformat(write["date"])
            kw.update(date=fmt_date(d, st.lang), slot=fmt_slot(write["slot"], st.lang))
            if st.outcome == "prepaid" or str(ndr.get("payment_mode", "COD")).upper() != "COD":
                key = "done_reattempt_paid"            # nothing to keep ready: it's paid online
        return Result(st, [t(key, st.lang, **kw)], events=[("write_confirmed", write)])
    if outcome == "rejected_pincode":
        st.status, st.pending = "awaiting_reply", None
        st.rejected_pincodes.append(write.get("pincode"))
        st.draft.pop("pincode", None)
        return Result(st, [t("pincode_not_serviceable", st.lang, pin=write.get("pincode"))],
                      events=[("write_rejected", {"why": "pincode"})])
    if outcome == "rejected":
        return Result(st, _handoff(st, "tms_rejected_write"), events=[("write_rejected", write)])
    # failed: stays write_pending; a background retry will finish it.
    return Result(st, [t("write_failed", st.lang)], events=[("write_queued", write)])


# ------------------------------------------------------------------ timers

def reminder(state: ConvState, ndr: dict, now: datetime | None = None) -> Result:
    """One nudge. If we were waiting for a yes, repeat what we read back,
    so the customer can just answer it; if a re-attempt we proposed is no
    longer bookable (its slot started meanwhile), ask for a new day instead."""
    st = ConvState.from_dict(state.to_dict())
    st.reminders += 1
    name, brand = _first_name(ndr), ndr.get("brand", "")
    if st.status == "awaiting_confirm" and st.pending:
        again = _readback(st, now)
        if again:
            return Result(st, [t("reminder_confirm", st.lang, name=name, brand=brand), again],
                          events=[("reminder_sent", {"waiting_for": "confirmation"})])
        st.pending, st.status = None, "awaiting_reply"
    return Result(st, [t("reminder", st.lang, name=name, brand=brand)], events=[("reminder_sent", {})])


def _readback(st: ConvState, now: datetime | None) -> str | None:
    p = st.pending or {}
    if p.get("action") == "reattempt":
        d = date.fromisoformat(p["date"])
        if now is not None:
            chk = dates.check((d - now.astimezone(dates.IST).date()).days, p["slot"], now)
            if not chk.ok:
                return None
        return t("confirm_reattempt", st.lang, date=fmt_date(d, st.lang), slot=fmt_slot(p["slot"], st.lang))
    if p.get("action") == "address_update":
        return t("confirm_address", st.lang, line1=p["line1"], landmark=p["landmark"], pin=p["pincode"])
    if p.get("action") == "prepaid":
        return t("confirm_prepaid", st.lang, amount=p.get("amount"))
    if p.get("action") == "rto":
        return t("confirm_rto", st.lang)
    return None


def no_reply_handoff(state: ConvState) -> Result:
    st = ConvState.from_dict(state.to_dict())
    st.status, st.handoff_reason = "handed_off", "no_reply"
    if st.customer_msgs == 0:
        st.outcome = "no_reply"
    # Nothing is sent to the customer: one reminder is the limit.
    return Result(st, [], events=[("handed_to_desk", {"why": "no_reply"})])


def eval_label(state: ConvState) -> str:
    """The single outcome label we compare with the gold set."""
    if state.outcome:
        return state.outcome
    if state.customer_msgs == 0:
        return "no_reply"
    return state.label or "handoff"
