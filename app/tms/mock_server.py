"""A local stand-in for Dellivery's TMS sandbox, for development and tests.

It behaves like Karan described: 50 NDRs per page, 30 requests per minute
per key (429 above that), random 500s, a pincode check, and writes that are
deduplicated only when an Idempotency-Key is sent. It can also "lose the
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
        self.rng = random.Random(seed)
        self.keys: set[str] = set()
        self.calls: dict[str, deque] = defaultdict(deque)
        self.ndrs: list[dict] = events if events is not None else self._load()
        self.by_awb = {n["awb"]: n for n in self.ndrs}
        self.served = {n["address"]["pincode"] for n in self.ndrs}
        self.idem: dict[str, dict] = {}
        self.writes: list[dict] = []          # every applied write, for assertions
        self.opted_out: set[str] = set()

    @staticmethod
    def _load() -> list[dict]:
        if not DATA.exists():
            return []
        return [json.loads(line) for line in DATA.read_text().splitlines() if line.strip()]

    def pincode_ok(self, pin: str) -> bool:
        return len(pin) == 6 and pin.isdigit() and pin[0] != "0" and pin not in UNSERVICEABLE

    def reattempts_for(self, awb: str) -> list[dict]:
        return [w for w in self.writes if w["awb"] == awb and w["action"] == "reattempt"]


def create_app(tms: MockTMS | None = None) -> FastAPI:
    tms = tms or MockTMS(float(os.getenv("MOCK_TMS_FAIL_RATE", "0.1")), float(os.getenv("MOCK_TMS_LOST_RATE", "0.05")))
    app = FastAPI(title="Mock Dellivery TMS")
    app.state.tms = tms

    def guard(key: str | None):
        if not key or key not in tms.keys:
            raise HTTPException(401, {"error": "invalid_api_key"})
        now = time.monotonic()
        q = tms.calls[key]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= tms.rate_limit:
            raise HTTPException(429, {"error": "rate_limited"}, headers={"Retry-After": "2"})
        q.append(now)
        if tms.rng.random() < tms.fail_rate:
            raise HTTPException(500, {"error": "internal"})

    def key_of(request: Request) -> str | None:
        return request.headers.get(ep.AUTH_HEADER)

    @app.post(ep.PATHS["create_tenant"])
    def create_tenant():
        k = "sk_test_" + secrets.token_hex(12)
        tms.keys.add(k)
        return {"api_key": k}

    @app.post("/_control")
    def control(body: dict):
        tms.fail_rate = float(body.get("fail_rate", tms.fail_rate))
        tms.lost_rate = float(body.get("lost_rate", tms.lost_rate))
        return {"fail_rate": tms.fail_rate, "lost_rate": tms.lost_rate}

    @app.get(ep.PATHS["list_ndrs"])
    def list_ndrs(request: Request, page: int = 1, per_page: int = ep.PAGE_SIZE):
        guard(key_of(request))
        per_page = min(per_page, ep.PAGE_SIZE)
        start = (page - 1) * per_page
        items = tms.ndrs[start:start + per_page]
        more = start + per_page < len(tms.ndrs)
        return {"items": items, "page": page, "next_page": page + 1 if more else None, "has_more": more}

    @app.get(ep.PATHS["get_shipment"])
    def get_shipment(awb: str, request: Request):
        guard(key_of(request))
        n = tms.by_awb.get(awb)
        if not n:
            raise HTTPException(404, {"error": "not_found"})
        return {**n, "writes": [w for w in tms.writes if w["awb"] == awb]}

    @app.get(ep.PATHS["get_ndr_by_awb"])
    def get_ndr(awb: str, request: Request):
        guard(key_of(request))
        n = tms.by_awb.get(awb)
        if not n:
            raise HTTPException(404, {"error": "not_found"})
        return n

    @app.get(ep.PATHS["check_pincode"])
    def check_pincode(pincode: str, request: Request):
        guard(key_of(request))
        return {"pincode": pincode, "serviceable": tms.pincode_ok(pincode)}

    def do_write(action: str, awb: str, body: dict, idem_key: str | None):
        if idem_key and idem_key in tms.idem:
            return tms.idem[idem_key]
        if action != "opt_out" and awb not in tms.by_awb:
            raise HTTPException(404, {"error": "not_found"})
        if action == "address_update" and not tms.pincode_ok(str(body.get("pincode", ""))):
            raise HTTPException(422, {"error": "pincode_not_serviceable"})
        if action == "reattempt" and body.get("slot") not in ("morning", "afternoon", "evening"):
            raise HTTPException(422, {"error": "invalid_slot"})
        rec = {"awb": awb, "action": action, "body": body, "idempotency_key": idem_key, "id": len(tms.writes) + 1}
        tms.writes.append(rec)
        if action == "opt_out":
            tms.opted_out.add(awb)
        resp = {"status": "accepted", "write_id": rec["id"], "action": action}
        if idem_key:
            tms.idem[idem_key] = resp
        if tms.rng.random() < tms.lost_rate:
            # Applied, but the caller never hears about it.
            raise HTTPException(500, {"error": "internal"})
        return resp

    def write_route(action: str, path: str):
        async def handler(request: Request, awb: str = ""):
            guard(key_of(request))
            body = await request.json() if await request.body() else {}
            target = awb or body.get("awb", "")
            return do_write(action, target, body, request.headers.get("Idempotency-Key"))
        app.post(path)(handler)

    write_route("reattempt", ep.PATHS["reattempt"])
    write_route("address_update", ep.PATHS["address"])
    write_route("prepaid", ep.PATHS["prepaid"])
    write_route("rto", ep.PATHS["rto"])
    write_route("opt_out", ep.PATHS["opt_out"])

    @app.exception_handler(HTTPException)
    async def http_exc(request, exc: HTTPException):
        return JSONResponse(exc.detail if isinstance(exc.detail, dict) else {"error": exc.detail},
                            status_code=exc.status_code, headers=exc.headers)

    return app


app = create_app()
