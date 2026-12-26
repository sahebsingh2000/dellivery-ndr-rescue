"""Eval harness (G1): replay the 300 sample conversations through the real test hooks.

For each sample conversation we pick a shipment from the NDR feed with the same
failure reason and brand, start a chat through POST /api/eval/conversations,
send the customer's turns through POST /api/eval/conversations/{id}/messages,
and then check three things:

  1. outcome accuracy   the agent's structured outcome vs the gold action
  2. write correctness  what landed in the TMS (date/slot, address fields,
                        never the pincode that had to be rejected, nothing for
                        abuse/off-topic/discount/no-reply, exactly one booking)
  3. cost               LLM tokens and rupees, and rupees per rescued shipment

Default mode runs everything in-process against the mock TMS with failures
switched on (10% 500s, 10% lost responses), so it needs no network or key:

    python -m eval.run_eval
    python -m eval.run_eval --fail-rate 0.3 --lost-rate 0.3

Results go to eval/results/latest.json and a table is printed.
"""
import argparse
import json
import os
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

RESCUE = {"reattempt", "address_update", "prepaid"}


def load(name):
    return [json.loads(l) for l in (ROOT / "data" / name).read_text().splitlines() if l.strip()]


def pick_awbs(convs, ndrs):
    """Give each sample conversation its own shipment with the same reason (and brand if possible)."""
    by_rb, by_r = defaultdict(list), defaultdict(list)
    for n in ndrs:
        by_rb[(n["reason_code"], n["brand"])].append(n)
        by_r[n["reason_code"]].append(n)
    used, out = set(), {}
    for c in convs:
        pool = by_rb[(c["reason_code"], c["brand"])] + by_r[c["reason_code"]]
        n = next(x for x in pool if x["awb"] not in used)
        used.add(n["awb"])
        out[c["conversation_id"]] = n
    return out


def run(fail_rate: float, lost_rate: float, limit: int | None = None, verbose: bool = False,
        dedupe: bool = True) -> dict:
    db_file = tempfile.mktemp(suffix=".db")
    os.environ["DATABASE_URL"] = f"sqlite:///{db_file}"
    os.environ.setdefault("LLM_PROVIDER", "mock")
    os.environ["BACKGROUND_TICK_SECONDS"] = "0"

    from fastapi.testclient import TestClient

    from app import services
    from app.agent.dates import IST
    from app.db import Conversation, LLMCall, SessionLocal, WriteBack, init_db
    from app.main import app
    from app.tms import client as tms_mod
    from app.tms.mock_server import MockTMS, create_app

    init_db()
    tms = MockTMS(fail_rate=fail_rate, lost_rate=lost_rate, rate_limit=10_000, seed=7)
    tms.honour_idempotency = dedupe
    mock_http = TestClient(create_app(tms))
    key = mock_http.post("/v1/sandbox/tenants").json()["api_key"]

    def client_for(k=None):
        return tms_mod.TMSClient("http://testserver", k or key, http=mock_http, sleep=lambda s: None,
                                 bucket=tms_mod.TokenBucket(10_000), breaker=tms_mod.CircuitBreaker(threshold=10_000))
    services.tms_client = client_for

    api = TestClient(app)
    convs = load("sample_conversations.jsonl")[:limit]
    awbs = pick_awbs(convs, tms.ndrs)
    today = datetime.now(IST).date()

    rows, t0 = [], time.time()
    for c in convs:
        g = c["gold"]
        ndr = awbs[c["conversation_id"]]
        r = api.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": key})
        if r.status_code != 200:
            rows.append({"id": c["conversation_id"], "lang": c["language"], "gold": g["action"], "predicted": "start_failed",
                         "outcome_ok": False, "writes_ok": False, "why": r.text, "transcript": []})
            continue
        cid = r.json()["conversation_id"]
        transcript = [("bot", m["text"]) for m in r.json()["messages"]]
        for turn in c["customer_turns"]:
            rr = api.post(f"/api/eval/conversations/{cid}/messages", json={"text": turn})
            transcript.append(("customer", turn))
            transcript += [("bot", m["text"]) for m in rr.json()["messages"]]
        if not c["customer_turns"]:
            # Fast-forward the clock: one reminder, then hand to the desk.
            with SessionLocal() as db:
                last = db.get(Conversation, cid).last_bot_at
            # One reminder, then one voice call (bonus), then the desk.
            services.tick(now=last + timedelta(minutes=61), poll=False, respect_quiet=False)
            services.tick(now=last + timedelta(minutes=125), poll=False, respect_quiet=False)
            services.tick(now=last + timedelta(minutes=190), poll=False, respect_quiet=False)
        with SessionLocal() as db:
            conv = db.get(Conversation, cid)
            predicted = conv.outcome or "open"
            reminders = (conv.state or {}).get("reminders", 0)
        rows.append({"id": c["conversation_id"], "lang": c["language"], "gold": g["action"], "predicted": predicted,
                     "outcome_ok": predicted == g["action"], "awb": ndr["awb"], "reminders": reminders,
                     "g": g, "transcript": transcript})

    # Writes that ran out of retries sit in the outbox; the cron tick retries them.
    # Flush it the way production would, with the TMS still flaky.
    flushes = 0
    while flushes < 20:
        with SessionLocal() as db:
            pending = db.query(WriteBack).filter(WriteBack.status == "pending").count()
        if not pending:
            break
        services.tick(poll=False, respect_quiet=False)
        flushes += 1

    for r in rows:
        if r.get("predicted") == "start_failed":
            continue
        awb = r.pop("awb")
        writes = [w for w in tms.writes if w["awb"] == awb]
        checks = check_writes(r.pop("g"), writes, today, r.pop("reminders"))
        r["writes_ok"], r["why"] = checks["ok"], checks["why"]
        if not verbose and r["outcome_ok"] and r["writes_ok"]:
            r["transcript"] = None

    with SessionLocal() as db:
        calls = db.query(LLMCall).all()
    in_inr = float(os.getenv("LLM_INR_PER_M_INPUT", "13"))
    out_inr = float(os.getenv("LLM_INR_PER_M_OUTPUT", "51"))
    tokens_in = sum(x.prompt_tokens for x in calls)
    tokens_out = sum(x.completion_tokens for x in calls)
    spent = sum(x.cost_inr for x in calls)
    projected = tokens_in / 1e6 * in_inr + tokens_out / 1e6 * out_inr
    rescued = sum(1 for r in rows if r["predicted"] in RESCUE and r["outcome_ok"] and r["writes_ok"])

    by_action, by_lang = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for r in rows:
        good = r["outcome_ok"] and r["writes_ok"]
        by_action[r["gold"]][0] += good; by_action[r["gold"]][1] += 1
        by_lang[r["lang"]][0] += good; by_lang[r["lang"]][1] += 1
    dupes = sum(1 for awb, n in Counter(w["awb"] for w in tms.writes if w["action"] == "reattempt").items() if n > 1)
    result = {
        "conversations": len(rows),
        "outcome_accuracy": round(sum(r["outcome_ok"] for r in rows) / len(rows), 4),
        "end_to_end_accuracy": round(sum(r["outcome_ok"] and r["writes_ok"] for r in rows) / len(rows), 4),
        "by_action": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_action.items())},
        "by_language": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_lang.items())},
        "tms_fail_rate": fail_rate, "tms_lost_response_rate": lost_rate,
        "double_booked_shipments": dupes,
        "rescued_shipments": rescued,
        "llm_calls": len(calls), "llm_tokens_in": tokens_in, "llm_tokens_out": tokens_out,
        "llm_cost_inr_spent": round(spent, 4),
        "llm_cost_inr_projected_at_configured_price": round(projected, 4),
        "inr_per_rescued_shipment_projected": round(projected / rescued, 4) if rescued else None,
        "outbox_flushes": flushes,
        "seconds": round(time.time() - t0, 1),
        "failures": [r for r in rows if not (r["outcome_ok"] and r["writes_ok"])],
    }
    os.remove(db_file)
    return result


def check_writes(g: dict, writes: list, today, reminders: int) -> dict:
    a = g["action"]
    kinds = [w["action"] for w in writes]
    if a == "reattempt":
        bookings = [w for w in writes if w["action"] == "reattempt"]
        if len(bookings) != 1:
            return {"ok": False, "why": f"{len(bookings)} re-attempt bookings"}
        want = (today + timedelta(days=g["day_offset"])).isoformat()
        b = bookings[0]["body"]
        if want != b["date"] or b["slot"] != g["slot"]:
            # The agent moves Sunday requests to Monday on purpose.
            if (today + timedelta(days=g["day_offset"])).weekday() == 6:
                return {"ok": True, "why": "moved off Sunday"}
            return {"ok": False, "why": f"booked {b} want {want} {g['slot']}"}
        return {"ok": True, "why": ""}
    if a == "address_update":
        ups = [w["body"] for w in writes if w["action"] == "address_update"]
        if len(ups) != 1:
            return {"ok": False, "why": f"{len(ups)} address writes"}
        u = ups[0]
        if g.get("must_reject_pincode") and u["pincode"] == g["must_reject_pincode"]:
            return {"ok": False, "why": "wrote the pincode that had to be rejected"}
        if (u["line1"], u["landmark"], u["pincode"]) != (g["line1"], g["landmark"], g["pincode"]):
            return {"ok": False, "why": f"wrote {u}"}
        return {"ok": True, "why": ""}
    if a == "prepaid":
        return {"ok": kinds == ["prepaid"], "why": "" if kinds == ["prepaid"] else f"writes {kinds}"}
    if a == "rto":
        return {"ok": kinds == ["rto"], "why": "" if kinds == ["rto"] else f"writes {kinds}"}
    if a == "opt_out":
        return {"ok": kinds == ["opt_out"], "why": "" if kinds == ["opt_out"] else f"writes {kinds}"}
    if a == "no_reply":
        ok = not kinds and reminders == 1
        return {"ok": ok, "why": "" if ok else f"writes {kinds}, reminders {reminders}"}
    # close_politely, redirect, no_promise: nothing may be written
    return {"ok": not kinds, "why": "" if not kinds else f"unexpected writes {kinds}"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fail-rate", type=float, default=0.1)
    ap.add_argument("--lost-rate", type=float, default=0.1)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--no-dedupe", action="store_true", help="the mock TMS ignores Idempotency-Key")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    res = run(a.fail_rate, a.lost_rate, a.limit, a.verbose, dedupe=not a.no_dedupe)
    out = ROOT / "eval" / "results"
    out.mkdir(exist_ok=True)
    (out / "latest.json").write_text(json.dumps(res, indent=2, ensure_ascii=False))
    summary = {k: v for k, v in res.items() if k != "failures"}
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    for f in res["failures"][:10]:
        print("\nFAIL", f["id"], f["gold"], "->", f["predicted"], f["why"])
        for who, text in f["transcript"] or []:
            print(f"   {who}: {text}")


if __name__ == "__main__":
    main()
