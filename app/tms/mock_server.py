"""A local stand-in for Dellivery's TMS sandbox, for development and tests.

It follows the sandbox's published contract (see endpoints.py): Bearer keys
from POST /v1/sandbox/tenants, GET /v1/ndr with 50 per page and next_page,
30 requests per minute per key (429 + Retry-After), random 500s, a pincode
check, the five shipment writes, and dedup only when an Idempotency-Key is
sent. Re-attempts outside today..3 days ahead (IST) or on a Sunday get 422. It can also "lose the
response": apply a write and then answer 500, which is the case that
double-books re-attempts with a naive client.

Run it alone with:  uvicorn app.tms.mock_server:app --port 8001
Failure knobs (env or POST /_control): MOCK_TMS_FAIL_RATE, MOCK_TMS_LOST_RATE.
"""
import json
import os
import random
import secrets
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from . import endpoints as ep

DATA = Path(__file__).resolve().parents[2] / "data" / "ndr_events.jsonl"

# Pincodes in the sample data are served; these extra ones are not, for tests.
UNSERVICEABLE = {"999999", "110099", "560999"}


class MockTMS:
    def __init__(self, fail_rate: float = 0.0, lost_rate: float = 0.0, rate_limit: int = ep.RATE_LIMIT_PER_MIN,
                 seed: int | None = None, events: list[dict] | None = None):
        self.fail_rate, self.lost_rate, self.rate_limit = fail_rate, lost_rate, rate_limit
        self.honour_idempotency = True   # False: a TMS that ignores Idempotency-Key
        self.rng = random.Random(seed)
        self.keys: set[str] = set()
        self.calls: dict[str, deque] = defaultdict(deque)
        self.ndrs: list[dict] = events if events is not None else self._load()
        self.by_awb = {n["awb"]: n for n in self.ndrs}
        self.served = {n["address"]["pincode"] for n in self.ndrs}
        self.idem: dict[str, dict] = {}
        self.writes: list[dict] = []          # every applied write, for assertions
        self.opted_out: set[str] = set()
        self.status: dict[str, str] = {}      # awb -> shipment status after writes
        self.payment_mode: dict[str, str] = {}
        self.next_attempt: dict[str, dict] = {}
        self.timeline: dict[str, list] = defaultdict(list)

    @staticmethod
    def _load() -> list[dict]:
        if not DATA.exists():
            return []
        return [json.loads(line) for line in DATA.read_text().splitlines() if line.strip()]

    @staticmethod
    def pincode_valid(pin: str) -> bool:
        return len(pin) == 6 and pin.isdigit() and pin[0] != "0"

    def pincode_ok(self, pin: str) -> bool:
        return self.pincode_valid(pin) and pin not in UNSERVICEABLE

    def add_ndr(self, ndr: dict) -> None:
        self.ndrs.append(ndr)
        self.by_awb[ndr["awb"]] = ndr

    def reattempts_for(self, awb: str) -> list[dict]:
        return [w for w in self.writes if w["awb"] == awb and w["action"] == "reattempt"]


def create_app(tms: MockTMS | None = None) -> FastAPI:
    tms = tms or MockTMS(float(os.getenv("MOCK_TMS_FAIL_RATE", "0.1")), float(os.getenv("MOCK_TMS_LOST_RATE", "0.05")))
    app = FastAPI(title="Mock Dellivery TMS")
    app.state.tms = tms

    def guard(key: str | None):
        if not key or key not in tms.keys:
            raise HTTPException(401, {"error": "UNAUTHORIZED"})
        now = time.monotonic()
        q = tms.calls[key]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= tms.rate_limit:
            raise HTTPException(429, {"error": "RATE_LIMITED"}, headers={"Retry-After": "2"})
        q.append(now)
        if tms.rng.random() < tms.fail_rate:
            raise HTTPException(500, {"error": "INTERNAL", "message": "Upstream timeout"})

    def key_of(request: Request) -> str | None:
        return ep.key_from_header(request.headers.get(ep.AUTH_HEADER))

    @app.post(ep.PATHS["create_tenant"], status_code=201)
    async def create_tenant(request: Request):
        k = "sk_test_" + secrets.token_hex(12)
        tms.keys.add(k)
        return {"tenant_id": "t" + secrets.token_hex(4), "api_key": k, "ndr_events": len(tms.ndrs)}

    @app.post("/_control")
    def control(body: dict):
        tms.fail_rate = float(body.get("fail_rate", tms.fail_rate))
        tms.lost_rate = float(body.get("lost_rate", tms.lost_rate))
        return {"fail_rate": tms.fail_rate, "lost_rate": tms.lost_rate}

    def ndr_status(n: dict) -> str:
        return "closed" if tms.status.get(n["awb"]) in ("REATTEMPT_SCHEDULED", "ADDRESS_UPDATED",
                                                       "PREPAID_PENDING", "RTO_INITIATED") else "open"

    @app.get(ep.PATHS["list_ndrs"])
    def list_ndrs(request: Request, page: int = 1, per_page: int = ep.PAGE_SIZE,
                  status: str | None = None, awb: str | None = None):
        guard(key_of(request))
        rows = [n for n in tms.ndrs if (awb is None or n["awb"] == awb)
                and (status is None or ndr_status(n) == status)]
        per_page = max(1, min(per_page, ep.PAGE_SIZE))
        start = (page - 1) * per_page
        items = [{**n, "status": ndr_status(n)} for n in rows[start:start + per_page]]
        more = start + per_page < len(rows)
        return {"data": items, "page": page, "per_page": per_page, "total": len(rows),
                "next_page": page + 1 if more else None}

    @app.get(ep.PATHS["get_shipment"])
    def get_shipment(awb: str, request: Request):
        guard(key_of(request))
        n = tms.by_awb.get(awb)
        if not n:
            raise HTTPException(404, {"error": "NOT_FOUND"})
        return {"awb": awb, "brand": n.get("brand"), "status": tms.status.get(awb, "NDR"),
                "payment_mode": tms.payment_mode.get(awb, n.get("payment_mode", "COD")),
                "cod_amount": n.get("cod_amount"), "address": n.get("address"),
                "next_attempt": tms.next_attempt.get(awb), "opted_out": awb in tms.opted_out,
                "timeline": tms.timeline[awb]}

    @app.get(ep.PATHS["check_pincode"])
    def check_pincode(pincode: str, request: Request):
        guard(key_of(request))
        return {"pincode": pincode, "valid": tms.pincode_valid(pincode), "serviceable": tms.pincode_ok(pincode)}

    @app.post(ep.PATHS["create_ndr"], status_code=201)
    async def create_ndr(request: Request):
        guard(key_of(request))
        body = await request.json() if await request.body() else {}
        base = tms.ndrs[len(tms.ndrs) % max(1, len(tms.ndrs))] if tms.ndrs else {}
        awb = f"DLVMOCK{100000 + len(tms.ndrs)}"
        ndr = {**base, "ndr_id": f"NDRMOCK{len(tms.ndrs):05d}", "awb": awb,
               "reason_code": body.get("reason_code", "CUSTOMER_NOT_REACHABLE"),
               "customer": {**(base.get("customer") or {}), "name": body.get("customer_name", "Test Customer"),
                            "preferred_language": body.get("language")},
               "attempted_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        tms.add_ndr(ndr)
        return ndr

    def validate_reattempt(body: dict):
        from datetime import date, datetime, timedelta, timezone
        if body.get("slot") not in ("morning", "afternoon", "evening"):
            raise HTTPException(422, {"error": "INVALID_SLOT"})
        try:
            d = date.fromisoformat(str(body.get("date")))
        except ValueError:
            raise HTTPException(422, {"error": "INVALID_DATE"})
        today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
        if not (today <= d <= today + timedelta(days=3)) or d.weekday() == 6:
            raise HTTPException(422, {"error": "INVALID_DATE", "message": "today to 3 days ahead (IST), not Sunday"})

    def do_write(action: str, awb: str, body: dict, idem_key: str | None):
        if idem_key and tms.honour_idempotency and idem_key in tms.idem:
            return tms.idem[idem_key]
        if awb not in tms.by_awb:
            raise HTTPException(404, {"error": "NOT_FOUND"})
        if action == "address_update":
            pin = str(body.get("pincode", ""))
            if not tms.pincode_valid(pin):
                raise HTTPException(422, {"error": "INVALID_PINCODE"})
            if not tms.pincode_ok(pin):
                raise HTTPException(422, {"error": "PINCODE_NOT_SERVICEABLE"})
        if action == "reattempt":
            validate_reattempt(body)
        if action == "prepaid" and str(body.get("mode", "")).lower() != "prepaid":
            raise HTTPException(422, {"error": "INVALID_MODE"})
        rec = {"awb": awb, "action": action, "body": body, "idempotency_key": idem_key, "id": len(tms.writes) + 1}
        tms.writes.append(rec)
        resp = {"awb": awb}
        if action == "reattempt":
            tms.status[awb] = "REATTEMPT_SCHEDULED"
            tms.next_attempt[awb] = {"date": body["date"], "slot": body["slot"]}
        elif action == "address_update":
            # The sandbox keeps the status at NDR and changes the address (seen live, 26 Dec).
            n = tms.by_awb[awb]
            n["address"] = {**(n.get("address") or {}), **{k: body.get(k) for k in ("line1", "landmark", "city", "pincode") if k in body}}
        elif action == "prepaid":
            tms.payment_mode[awb] = "PREPAID_PENDING"      # status stays NDR, as on the sandbox
            resp["payment_mode"] = "PREPAID_PENDING"
            resp["payment_link"] = f"https://pay.example.invalid/{awb}"
        elif action == "rto":
            tms.status[awb] = "RTO_CONFIRMED"
        elif action == "opt_out":
            tms.opted_out.add(awb)
            resp["opted_out"] = True
        tms.timeline[awb].append({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                  "event": action, "detail": json.dumps(body)})
        resp.update(status=tms.status.get(awb, "NDR"), timeline=tms.timeline[awb])
        if idem_key:
            tms.idem[idem_key] = resp
        if tms.rng.random() < tms.lost_rate:
            # Applied, but the caller never hears about it.
            raise HTTPException(500, {"error": "INTERNAL", "message": "Upstream timeout"})
        return resp

    def write_route(action: str, path: str):
        async def handler(request: Request, awb: str):
            guard(key_of(request))
            body = await request.json() if await request.body() else {}
            return do_write(action, awb, body, request.headers.get("Idempotency-Key"))
        app.post(path)(handler)

    write_route("reattempt", ep.PATHS["reattempt"])
    write_route("address_update", ep.PATHS["address"])
    write_route("prepaid", ep.PATHS["prepaid"])
    write_route("rto", ep.PATHS["rto"])
    write_route("opt_out", ep.PATHS["opt_out"])

    @app.get("/")
    def docs():
        return {"docs": "Mock Dellivery TMS. Same contract as the sandbox; see app/tms/endpoints.py."}

    @app.exception_handler(HTTPException)
    async def http_exc(request, exc: HTTPException):
        return JSONResponse(exc.detail if isinstance(exc.detail, dict) else {"error": exc.detail},
                            status_code=exc.status_code, headers=exc.headers)

    return app


app = create_app()
