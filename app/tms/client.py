"""A careful client for Dellivery's fragile TMS.

What it guarantees, and how:

* Rate limit (30 requests/min per key): one token bucket per API key,
  shared by every caller in the process. Callers wait for a token instead
  of getting a 429. A 429 that still arrives is honoured via Retry-After.
* Flaky 500s and timeouts: retried with exponential backoff and jitter,
  up to `max_attempts`. 4xx errors are not retried (they won't fix themselves).
* A dead sandbox: a circuit breaker opens after 5 failures in a row and
  fails fast for 30 seconds, so we don't hammer it.
* Pagination: `iter_ndrs` follows pages until the TMS says there are no more.
* Idempotent writes (no double re-attempts): every write carries an
  `Idempotency-Key` derived from the shipment, the action and the payload.
  A retry after a lost response sends the same key, and the TMS dedupes it.
  The same key is reused if the write is retried later from the outbox.
"""
import hashlib
import json
import logging
import random
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Iterator, Optional

import httpx

from . import endpoints as ep

log = logging.getLogger("tms")


class TMSError(Exception):
    def __init__(self, kind: str, status: int | None = None, body: Any = None):
        super().__init__(f"{kind} (status={status})")
        self.kind = kind          # "client" (4xx) | "unavailable" (retries ran out) | "circuit_open"
        self.status = status
        self.body = body


@dataclass
class WriteResult:
    outcome: str                  # ok | rejected | rejected_pincode | failed
    status: int | None = None
    body: Any = None
    attempts: int = 0
    idempotency_key: str = ""


class TokenBucket:
    """`rate` tokens per `per` seconds, refilled continuously."""

    def __init__(self, rate: int, per: float = 60.0, clock: Callable[[], float] = time.monotonic):
        self.capacity = rate
        self.tokens = float(rate)
        self.fill_rate = rate / per
        self.clock = clock
        self.updated = clock()
        self.lock = threading.Lock()

    def wait_time(self) -> float:
        """Take a token if one is free and return 0, else return seconds to wait."""
        with self.lock:
            now = self.clock()
            self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.fill_rate)
            self.updated = now
            if self.tokens >= 1:
                self.tokens -= 1
                return 0.0
            return (1 - self.tokens) / self.fill_rate

    def acquire(self, sleep: Callable[[float], None] = time.sleep, max_wait: float = 120.0) -> None:
        waited = 0.0
        while True:
            w = self.wait_time()
            if w == 0:
                return
            if waited + w > max_wait:
                raise TMSError("rate_limited_locally")
            sleep(w)
            waited += w


class CircuitBreaker:
    def __init__(self, threshold: int = 5, cooldown: float = 30.0, clock=time.monotonic):
        self.threshold, self.cooldown, self.clock = threshold, cooldown, clock
        self.failures = 0
        self.opened_at: Optional[float] = None

    def allow(self) -> bool:
        if self.opened_at is None:
            return True
        if self.clock() - self.opened_at >= self.cooldown:
            return True           # half-open: let one request through
        return False

    def record(self, ok: bool) -> None:
        if ok:
            self.failures, self.opened_at = 0, None
        else:
            self.failures += 1
            if self.failures >= self.threshold:
                self.opened_at = self.clock()


_buckets: dict[str, TokenBucket] = {}
_breakers: dict[str, CircuitBreaker] = {}
_registry_lock = threading.Lock()


def _bucket_for(key: str) -> TokenBucket:
    with _registry_lock:
        if key not in _buckets:
            _buckets[key] = TokenBucket(ep.RATE_LIMIT_PER_MIN)
        return _buckets[key]


def _breaker_for(key: str) -> CircuitBreaker:
    with _registry_lock:
        if key not in _breakers:
            _breakers[key] = CircuitBreaker()
        return _breakers[key]


def idempotency_key(awb: str, action: str, payload: dict) -> str:
    """Same shipment + action + payload -> same key, across retries and restarts."""
    raw = json.dumps({"awb": awb, "action": action, "payload": payload}, sort_keys=True)
    return "ndr-" + hashlib.sha256(raw.encode()).hexdigest()[:32]


class TMSClient:
    def __init__(self, base_url: str, api_key: str, *, max_attempts: int = 5, base_delay: float = 0.5,
                 timeout: float = 10.0, transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep, bucket: TokenBucket | None = None,
                 breaker: CircuitBreaker | None = None, http: httpx.Client | None = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.max_attempts = max_attempts
        self.base_delay = base_delay
        self.sleep = sleep
        self.bucket = bucket or _bucket_for(api_key)
        self.breaker = breaker or _breaker_for(api_key)
        self.http = http or httpx.Client(base_url=self.base_url, timeout=timeout, transport=transport)
        self.http.headers[ep.AUTH_HEADER] = ep.auth_value(api_key)
        self.calls = 0            # for tests and metrics

    # ------------------------------------------------------------ core

    def _request(self, method: str, path: str, *, json_body: dict | None = None,
                 params: dict | None = None, headers: dict | None = None) -> httpx.Response:
        last_exc: Exception | None = None
        for attempt in range(1, self.max_attempts + 1):
            if not self.breaker.allow():
                raise TMSError("circuit_open")
            self.bucket.acquire(sleep=self.sleep)
            self.calls += 1
            try:
                r = self.http.request(method, path, json=json_body, params=params, headers=headers)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                # The request may or may not have reached the TMS. For writes the
                # Idempotency-Key makes the retry safe.
                last_exc = e
                self.breaker.record(False)
                log.info("tms %s %s attempt %d: %s", method, path, attempt, type(e).__name__)
            else:
                if r.status_code < 400:
                    self.breaker.record(True)
                    return r
                if r.status_code == 429:
                    self.breaker.record(True)  # the server is alive, just busy
                    retry_after = float(r.headers.get("Retry-After", "2") or 2)
                    self.sleep(min(retry_after, 30))
                    continue
                if r.status_code >= 500 or r.status_code == 408:
                    self.breaker.record(False)
                    last_exc = TMSError("server", r.status_code, _safe_json(r))
                    log.info("tms %s %s attempt %d: %d", method, path, attempt, r.status_code)
                else:
                    self.breaker.record(True)
                    raise TMSError("client", r.status_code, _safe_json(r))
            if attempt < self.max_attempts:
                delay = self.base_delay * (2 ** (attempt - 1))
                self.sleep(delay + random.uniform(0, delay / 2))
        raise TMSError("unavailable", getattr(last_exc, "status", None))

    # ------------------------------------------------------------ reads

    def iter_ndrs(self, status: str | None = "open", max_pages: int = 100) -> Iterator[dict]:
        """Yield every NDR across pages. Stops when next_page is null, or on an
        empty page if the TMS sends no next_page at all."""
        page = 1
        for _ in range(max_pages):
            params = {"page": page, "per_page": ep.PAGE_SIZE}
            if status:
                params["status"] = status
            body = _safe_json(self._request("GET", ep.PATHS["list_ndrs"], params=params)) or {}
            items = _items(body)
            for it in items:
                yield it
            if not items:
                return
            if isinstance(body, dict) and ("next_page" in body or "has_more" in body):
                nxt, has_more = body.get("next_page"), body.get("has_more")
                if not nxt and has_more is not True:
                    return
                page = nxt if isinstance(nxt, int) else page + 1
            else:
                if len(items) < ep.PAGE_SIZE:
                    return
                page += 1

    def get_shipment(self, awb: str) -> dict:
        return _safe_json(self._request("GET", ep.PATHS["get_shipment"].format(awb=awb))) or {}

    def get_ndr(self, awb: str) -> dict:
        """The NDR for one shipment: GET /v1/ndr?awb=. If the TMS holds more
        than one for the AWB, the open one from the latest attempt wins."""
        body = _safe_json(self._request("GET", ep.PATHS["list_ndrs"], params={"awb": awb})) or {}
        items = [n for n in _items(body) if isinstance(n, dict) and n.get("awb") == awb] or \
            ([body] if isinstance(body, dict) and body.get("awb") == awb else [])
        if not items:
            return {}

        def rank(n):
            is_open = str(n.get("status", "open")).lower() not in ("closed", "resolved")
            return (is_open, str(n.get("attempted_at") or n.get("created_at") or ""), n.get("attempt_no") or 0)
        return max(items, key=rank)

    def pincode_serviceable(self, pincode: str) -> Optional[bool]:
        """True/False from the TMS, or None if it couldn't be checked."""
        try:
            body = _safe_json(self._request("GET", ep.PATHS["check_pincode"].format(pincode=pincode))) or {}
        except TMSError as e:
            if e.kind == "client" and e.status in (404, 422):
                return False
            return None
        if body.get("valid") is False:
            return False
        return bool(body.get("serviceable", body.get("is_serviceable", False)))

    # ------------------------------------------------------------ writes

    def write(self, awb: str, action: str, payload: dict) -> WriteResult:
        path_key = {"reattempt": "reattempt", "address_update": "address", "prepaid": "prepaid",
                    "rto": "rto", "opt_out": "opt_out"}[action]
        path = ep.PATHS[path_key].format(awb=awb)
        body = payload
        key = idempotency_key(awb, action, payload)
        calls_before = self.calls
        try:
            r = self._request("POST", path, json_body=body, headers={"Idempotency-Key": key})
            return WriteResult("ok", r.status_code, _safe_json(r), self.calls - calls_before, key)
        except TMSError as e:
            attempts = self.calls - calls_before
            if e.kind == "client":
                if e.status == 409:
                    # Already applied with this key (or same booking exists): treat as done.
                    return WriteResult("ok", 409, e.body, attempts, key)
                text = json.dumps(e.body or {}).lower()
                if action == "address_update" and "pincode" in text:
                    return WriteResult("rejected_pincode", e.status, e.body, attempts, key)
                return WriteResult("rejected", e.status, e.body, attempts, key)
            return WriteResult("failed", e.status, e.body, attempts, key)


def _items(body) -> list:
    if isinstance(body, list):
        return body
    if isinstance(body, dict):
        for k in ("data", "items", "ndrs", "results"):
            if isinstance(body.get(k), list):
                return body[k]
    return []


def _safe_json(r: httpx.Response):
    try:
        return r.json()
    except Exception:
        return None
