"""A sample day for the ops console, so a first visit shows a working desk.

On a fresh database (Render's free plan restarts with an empty SQLite file) the
app replays some of the pilot's sample conversations through the real engine,
against the in-process demo TMS, never the sandbox. Times are spread over the
last few hours so the metrics read like a shift. Every seeded chat is on the
channel "sample", so a judge can filter it in or out. Turn off with SEED_SAMPLE_DAY=false.
"""
import json
import logging
import random
from datetime import timedelta
from pathlib import Path

from sqlalchemy import func, select

from . import config, services
from .db import Conversation, Event, Message, SessionLocal, utcnow
from .tms.demo import DEMO_KEY

log = logging.getLogger("seed")
DATA = Path(__file__).resolve().parent.parent / "data"


def seed_sample_day(n: int = 60, seed: int = 26) -> int:
    with SessionLocal() as db:
        if db.scalar(select(func.count(Conversation.id)).where(Conversation.channel == "sample")):
            return 0
    rng = random.Random(seed)
    convs = [json.loads(x) for x in (DATA / "sample_conversations.jsonl").read_text().splitlines() if x.strip()]
    ndrs = [json.loads(x) for x in (DATA / "ndr_events.jsonl").read_text().splitlines() if x.strip()]
    by_reason: dict[str, list] = {}
    for x in ndrs:
        by_reason.setdefault(x["reason_code"], []).append(x)
    rng.shuffle(convs)
    picked = convs[:n]
    now = utcnow()
    made = 0
    for i, sc in enumerate(picked):
        pool = by_reason.get(sc["reason_code"]) or ndrs
        ndr = dict(pool[(i * 7) % len(pool)])
        ndr["ndr_id"] = f"SAMPLE-{i:03d}"
        ndr["brand"] = sc.get("brand") or ndr.get("brand")
        ndr["customer"] = {**ndr["customer"], "phone": f"90000{10000 + i}", "preferred_language": sc.get("language")}
        # Started 10 minutes to 7 hours ago; the courier's failed attempt a few minutes before that.
        age = timedelta(minutes=rng.randint(10, 420))
        ndr["attempted_at"] = (now - age - timedelta(minutes=rng.randint(1, 24))).isoformat()
        try:
            conv, _ = services.ingest_ndr(ndr, channel="sample", tms_key=DEMO_KEY)
            for text in sc["customer_turns"]:
                services.customer_message(conv.id, text)
            if not sc["customer_turns"]:
                # Nobody answered: one reminder, one voice call, then the desk, as on a real shift.
                for _ in range(3):
                    services.demo_skip_ahead(conv.id)
        except Exception:  # noqa: BLE001 - a sample day is a nice-to-have
            log.exception("seed: conversation %s failed", i)
            continue
        made += 1
        with SessionLocal() as db:
            c = db.get(Conversation, conv.id)
            shift = (now - age) - services._as_aware(c.created_at)
            for col in ("created_at", "first_contact_at", "last_bot_at", "last_customer_at"):
                v = services._as_aware(getattr(c, col))
                if v is not None:
                    setattr(c, col, v + shift)
            if c.first_contact_at:
                c.first_contact_at = c.created_at + timedelta(seconds=rng.randint(20, 240))
            if c.resolved_at:
                c.resolved_at = (c.first_contact_at or c.created_at) + timedelta(minutes=rng.randint(4, 95))
            c.updated_at = max(x for x in (c.resolved_at, services._as_aware(c.last_customer_at),
                                           services._as_aware(c.last_bot_at), c.created_at) if x is not None)
            # Row by row: SQL date arithmetic differs between SQLite and Postgres.
            for row in list(db.scalars(select(Message).where(Message.conversation_id == c.id))) + \
                    list(db.scalars(select(Event).where(Event.conversation_id == c.id))):
                if row.created_at is not None:
                    row.created_at = services._as_aware(row.created_at) + shift
            db.commit()
    # Two chats a desk agent took over, so the console shows a human at work.
    with SessionLocal() as db:
        open_ones = db.scalars(select(Conversation.id).where(Conversation.channel == "sample",
                                                             Conversation.status == "handed_off").limit(2)).all()
    users = list(config.console_users())
    agent = "fatima" if "fatima" in users else (users[0] if users else None)
    for cid in open_ones if agent else []:
        services.take_over(cid, agent)
        services.agent_message(cid, agent, "Hi, this is Fatima from the Dellivery delivery desk. I'm looking into this for you now.")
    log.info("seeded a sample day: %d conversations", made)
    return made
