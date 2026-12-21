"""An in-process copy of the mock TMS for demo chats on the live site.

Demo chats started from the home page write here instead of the real
sandbox, so visitors can't touch the sandbox's data. It runs the same
TMSClient code (retries, idempotency keys), with a few failures switched on
so the timeline shows retries working.
"""
import threading

from fastapi.testclient import TestClient

from .client import CircuitBreaker, TMSClient, TokenBucket
from .mock_server import MockTMS, create_app

DEMO_KEY = "demo"
_lock = threading.Lock()
_state: dict = {}


def demo_client() -> TMSClient:
    with _lock:
        if not _state:
            tms = MockTMS(fail_rate=0.1, lost_rate=0.1, rate_limit=10_000, seed=None)
            http = TestClient(create_app(tms))
            key = http.post("/v1/sandbox/tenants").json()["api_key"]
            _state.update(tms=tms, http=http, key=key)
    return TMSClient("http://testserver", _state["key"], http=_state["http"], base_delay=0.2,
                     bucket=TokenBucket(10_000), breaker=CircuitBreaker(threshold=10_000))
