"""Live smoke test against the TMS sandbox: /api/selfcheck?token=<CRON_TOKEN>.

It creates its own throwaway sandbox tenant (so it never touches anyone
else's data), then runs the same path a grader's harness would:

  1. POST /v1/sandbox/tenants            get a key
  2. GET  /v1/ndr?status=open            the feed and its envelope
  3. the test hook flow in-process       eval_start -> "tomorrow evening" -> "yes"
  4. GET  /v1/shipments/{awb}            did the re-attempt land, exactly once
  5. GET  /v1/pincodes/...               a served pincode and a malformed one
  6. a write the TMS must refuse         a re-attempt 9 days out, to see its error format
  7. the hook's errors over HTTP          unknown AWB 404, bad key 401, missing field 422, GET 405

The report shows field names, statuses and the bot's replies, never customer
names, phone numbers or addresses. About 10 TMS calls, well under the limit.
"""
import time
from datetime import timedelta

import httpx

from . import config, services
from .agent.dates import IST
from .agent.safety import mask_pii
from .tms import endpoints as ep


def _shape(v, depth: int = 0):
    """Keys and types only, so the report carries no customer data."""
    if isinstance(v, dict):
        return {k: _shape(x, depth + 1) for k, x in v.items()} if depth < 2 else "{...}"
    if isinstance(v, list):
        return [_shape(v[0], depth + 1), f"({len(v)} items)"] if v else []
    return type(v).__name__


def run(full: bool = False) -> dict:
    base = config.TMS_BASE_URL.rstrip("/")
    report: dict = {"tms_base_url": base, "steps": []}

    def step(name, ok, **info):
        report["steps"].append({"step": name, "ok": bool(ok), **info})
        return ok

    t0 = time.time()
    try:
        r = httpx.post(base + ep.PATHS["create_tenant"], json={"name": "ndr-rescue-selfcheck"}, timeout=20)
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        key = body.get("api_key") or body.get("key") or body.get("token")
        if not step("create_tenant", r.status_code < 300 and key, status=r.status_code, shape=_shape(body)):
            return report
    except Exception as e:  # noqa: BLE001 - this is a diagnostic
        step("create_tenant", False, error=type(e).__name__)
        return report

    client = services.tms_client(key)
    try:
        r = client._request("GET", ep.PATHS["list_ndrs"], params={"status": "open", "page": 1, "per_page": 50})
        feed = r.json()
        items = feed.get("data") or []
        step("ndr_feed", items, envelope=sorted(feed.keys()) if isinstance(feed, dict) else type(feed).__name__,
             page_size=len(items),
             item_shape=_shape(items[0]) if items else None, total=feed.get("total"))
    except services.TMSError as e:
        step("ndr_feed", False, error=e.kind, status=e.status, body=e.body)
        return report

    target = next((n for n in items if n.get("reason_code") in ("CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED")),
                  items[0] if items else None)
    if not target:
        return report
    awb = target["awb"]
    name = ((target.get("customer") or {}).get("name") or "")
    known = [name, *name.split(), (target.get("address") or {}).get("line1", "")]

    def clean(texts):
        return [mask_pii(t, known) for t in texts]
    try:
        conv_id, first = services.eval_start(awb, key)
        step("hook_start", first, reason=target.get("reason_code"), replies=clean(first))
        want = "tomorrow evening"          # a Sunday is moved to Monday and read back
        r1 = services.customer_message(conv_id, want)
        step("hook_reply_slot", r1, said=want, replies=clean(r1))
        r2 = services.customer_message(conv_id, "yes")
        step("hook_reply_yes", r2, replies=clean(r2))
    except services.TMSError as e:
        step("hook_flow", False, error=e.kind, status=e.status, body=e.body)
        return report

    try:
        ship = client.get_shipment(awb)
        tl = ship.get("timeline") or []
        n_re = sum(1 for x in tl if "reattempt" in str(x.get("event", "")).lower() or "reattempt" in str(x).lower())
        step("shipment_after_write", ship.get("next_attempt"), shipment_shape=_shape(ship),
             status=ship.get("status"), next_attempt=ship.get("next_attempt"), reattempt_events=n_re)
    except services.TMSError as e:
        step("shipment_after_write", False, error=e.kind, status=e.status)

    for pin in (target.get("address", {}).get("pincode") or "400021", "40002"):
        try:
            body = client._request("GET", ep.PATHS["check_pincode"].format(pincode=pin)).json()
            step(f"pincode_{'served' if len(pin) == 6 else 'malformed'}", True, response=body)
        except services.TMSError as e:
            step(f"pincode_{pin}", False, error=e.kind, status=e.status, body=e.body)

    far = (services.datetime.now(IST).date() + timedelta(days=9)).isoformat()
    try:
        client._request("POST", ep.PATHS["reattempt"].format(awb=awb),
                        json_body={"date": far, "slot": "morning", "note": "selfcheck: must be refused"},
                        headers={"Idempotency-Key": f"selfcheck-{awb}-{far}"})
        step("tms_refuses_bad_date", False, note="the TMS accepted a date 9 days out")
    except services.TMSError as e:
        step("tms_refuses_bad_date", e.kind == "client", status=e.status, body=e.body)

    _hook_errors(step, key, awb)
    if full:
        _other_writes(report, step, client, key, items, used={awb})
    _llm_check(step)

    report["seconds"] = round(time.time() - t0, 1)
    report["ok"] = all(s["ok"] for s in report["steps"])
    return report


def _other_writes(report, step, client, key, items, used):
    """?full=1: the other four write types, each in another language, each read back from the TMS."""
    pin = "400013"
    flows = [
        ("address_update_ta", "ADDRESS_ISSUE", ["கதவு எண் 12, ரோஸ் அபார்ட்மெண்ட்ஸ், SBI ATM அருகில், " + pin, "ஆம்"],
         lambda sh: str((sh.get("address") or {}).get("pincode")) == pin),
        ("prepaid_hinglish", "COD_NOT_READY", ["online pay kar dunga", "haan"],
         lambda sh: "PREPAID" in str(sh.get("status", "")).upper() or str(sh.get("payment_mode", "")).lower().startswith("prepaid")),
        ("rto_hi", "CUSTOMER_REFUSED", ["मैंने यह ऑर्डर नहीं किया, मुझे नहीं चाहिए", "हाँ"],
         lambda sh: str(sh.get("status", "")).upper().startswith("RTO")),
        ("stop_en", None, ["STOP"], lambda sh: sh.get("opted_out") is True),
    ]
    for name, reason, turns, landed in flows:
        n = next((x for x in items if x["awb"] not in used and (reason is None or x.get("reason_code") == reason)), None)
        if not n:
            step(name, False, note="no NDR with that reason on the first page")
            continue
        used.add(n["awb"])
        known = [(n.get("customer") or {}).get("name", ""), (n.get("address") or {}).get("line1", "")]
        try:
            conv_id, first = services.eval_start(n["awb"], key)
            replies = []
            for text in turns:
                replies += services.customer_message(conv_id, text)
            sh = client.get_shipment(n["awb"])
            step(name, landed(sh), said=turns, replies=[mask_pii(t, known) for t in replies],
                 status=sh.get("status"), payment_mode=sh.get("payment_mode"), opted_out=sh.get("opted_out"),
                 pincode=(sh.get("address") or {}).get("pincode"), timeline_events=len(sh.get("timeline") or []))
        except services.TMSError as e:
            step(name, False, error=e.kind, status=e.status, body=e.body)


def _hook_errors(step, key, awb):
    """The test hook through our own HTTP layer, against the real TMS, when the caller gets it wrong:
    each must answer JSON with the right status in a few seconds, never a 502."""
    from fastapi.testclient import TestClient   # lazy: main imports this module
    from .main import app
    api = TestClient(app, raise_server_exceptions=False)
    cases = [
        ("hook_unknown_awb", "POST", {"awb": "DLVNOSUCHAWB000", "tms_api_key": key}, 404, "NDR_NOT_FOUND"),
        ("hook_bad_key", "POST", {"awb": awb, "tms_api_key": "sk_test_selfcheck_not_a_key"}, 401, "TMS_UNAUTHORIZED"),
        ("hook_missing_field", "POST", {"awb": awb}, 422, "INVALID_REQUEST"),
        ("hook_wrong_method", "GET", None, 405, "METHOD_NOT_ALLOWED"),
    ]
    for name, method, body, want, code in cases:
        t = time.time()
        try:
            r = api.request(method, "/api/eval/conversations", json=body)
            got = r.json().get("error", {}).get("code") if r.headers.get("content-type", "").startswith(
                "application/json") else None
            step(name, r.status_code == want and got == code, status=r.status_code, code=got,
                 ms=round((time.time() - t) * 1000))
        except Exception as e:  # noqa: BLE001 - this is a diagnostic
            step(name, False, error=type(e).__name__)


def _llm_check(step):
    """Is the LLM fallback set up, and does it answer? It reads only phrases the rules
    can't, so this sends one made-up phrase with no customer data."""
    reader = services._llm
    if not reader.active:
        step("llm_fallback", True, provider="mock", note="no LLM key set; the rules handle every message")
        return
    t0 = time.time()
    reader.cooldown_until, reader.last_error = 0.0, ""      # a fresh try, whatever earlier calls hit
    p = reader("bhai main kal raat tak bahar hu, uske baad wale din shaam ko de jana", "hinglish")
    step("llm_fallback", p is not None, provider=reader.provider, model=reader.model,
         intent=getattr(p, "intent", None), day_offset=getattr(p, "day_offset", None), slot=getattr(p, "slot", None),
         ms=int((time.time() - t0) * 1000), error=reader.last_error or None)
