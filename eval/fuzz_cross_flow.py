"""Random cross-flow chats against the engine, checking invariants."""
import random, sys
from datetime import datetime, date, timedelta
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__))))
from app.agent import engine
from app.agent.dates import IST
POOL = ["deliver tomorrow", "tomorrow evening", "kal shaam ko de do", "कल सुबह", "நாளை மாலை", "evening", "morning",
        "day after tomorrow", "asap", "any time tomorrow", "yes", "haan", "ஆம்", "हाँ", "no", "nahi", "ok",
        "Flat 12B, Sunrise Apartments", "near Big Bazaar", "560034", "Flat 9, Lake View, near the lake, 400013",
        "deliver tomorrow evening to Flat 4, Rose Villa, near SBI ATM, 400013", "address is correct", "पता सही है",
        "the address is wrong", "pay online", "send me a payment link", "I don't want it", "return it",
        "who is this?", "how much do I pay?", "already received", "talk to a person", "give me a discount",
        "what's the weather", "useless courier", "sunday morning", "next week", "123456", "STOP",
        "actually make it morning", "change address to House 7, MG Road, near Metro, 110016", "kal nahi parso",
        # side remarks and edge tests (27 Dec): answered, then the open question again; nothing booked by them
        "hello", "thanks", "where is my parcel?", "are you a bot?", "what time exactly?", "the box was damaged",
        "can I pick it up?", "I was home, the courier lied", "next month", "at 3am", "can I pay half?",
        "deliver it to my office", "what did I order?", "why did the delivery fail?", "asdfgh", "lol", "maybe",
        "deliver tomorrow and give me 10% off", "call me on 9876543210", "नमस्ते", "வணக்கம்", "parcel kahan hai"]
SIDE = {"hello", "thanks", "where is my parcel?", "are you a bot?", "what time exactly?", "next month", "lol",
        "asdfgh", "maybe", "what did I order?", "why did the delivery fail?", "नमस्ते", "வணக்கம்", "parcel kahan hai",
        "I was home, the courier lied", "can I pay half?"}
REASONS = ["CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "FUTURE_DELIVERY_REQUESTED", "CUSTOMER_REFUSED", "COD_NOT_READY"]
bad = {}
def flag(k, ex):
    bad.setdefault(k, []).append(ex)
rng = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
N = int(sys.argv[2]) if len(sys.argv) > 2 else 3000
for i in range(N):
    now = datetime(2026, 12, 21, 8, 0, tzinfo=IST) + timedelta(hours=rng.randint(0, 6*24))
    reason = rng.choice(REASONS)
    n = {"reason_code": reason, "brand": "boAt", "cod_amount": 649, "awb": "DLV1", "payment_mode": "COD",
         "customer": {"name": "Asha Rao", "preferred_language": None}, "items": [{"name": "Trimmer"}]}
    ctx = engine.Ctx(now=now, pincode_ok=lambda p: p != "123456")
    r = engine.start(n, ctx); st = r.state
    turns = [rng.choice(POOL) for _ in range(rng.randint(1, 6))]
    log, writes, paid, opted = [("BOT", x) for x in r.replies], [], False, False
    for text in turns:
        r = engine.on_message(st, text, n, ctx)
        if opted and r.replies:
            flag("message_after_stop", (reason, turns))
        if not r.replies and not r.write and r.state.status not in ("handed_off", "opted_out", "closed"):
            flag("silent", (reason, turns, text))
        st = r.state; log += [("CUS", text)] + [("BOT", x) for x in r.replies]
        bots = [x for w_, x in log if w_ == "BOT"]
        cus = [x for w_, x in log if w_ == "CUS"]
        if len(bots) >= 3 and bots[-1] == bots[-2] == bots[-3] and len(cus) >= 3 and len(set(cus[-3:])) == 3 \
                and st.status not in ("handed_off", "closed", "resolved", "opted_out"):
            flag("same_reply_3x", (reason, turns, bots[-1][:120]))
        if r.write and text in SIDE:
            flag("write_from_side_remark", (reason, turns, text))
        if r.write:
            w = r.write; writes.append(w)
            if w["action"] == "opt_out":
                opted = True
            if w["action"] == "reattempt":
                d = date.fromisoformat(w["date"])
                today = now.astimezone(IST).date()
                if d.weekday() == 6 or not (0 <= (d - today).days <= 3):
                    flag("bad_date", (str(now), w, turns))
                if reason == "ADDRESS_ISSUE" and not st.address_ok and not any(x["action"] == "address_update" for x in writes[:-1]):
                    flag("rebook_wrong_address", (turns, log))
            if [x["action"] for x in writes].count(w["action"]) > 1:
                flag("same_write_twice", (reason, turns))
            r2 = engine.after_write(st, w, "ok", n, ctx); st = r2.state
            log += [("BOT", x) for x in r2.replies]
            if w["action"] == "prepaid":
                paid = True
            if paid and w["action"] == "reattempt" and any("ready" in x for x in r2.replies):
                flag("cash_after_prepaid", turns)
        # a "To confirm" or read-back must precede every write except opt-out
    for who, x in log:
        if who == "BOT" and ("{" in x or "}" in x):
            flag("template_hole", x)
for k, v in bad.items():
    print(k, len(v))
    for ex in v[:3]:
        print("   ", ex if not isinstance(ex, tuple) or len(str(ex)) < 1500 else str(ex)[:1500])
print("done", N, "chats;", "no invariant broken" if not bad else "")
