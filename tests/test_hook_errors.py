"""The test hooks under every way a caller or the TMS can go wrong.

Every answer on /api/ must be JSON with a proper status: never a 502, never an
HTML error page. The last test replays the pattern the checker sent on 27 Dec
(10 fast starts that the TMS refused, then a good start and one message).
"""
import os
import tempfile
import threading

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///" + tempfile.mktemp(suffix=".db"))
os.environ["LLM_PROVIDER"] = "mock"
os.environ["BACKGROUND_TICK_SECONDS"] = "0"

from fastapi.testclient import TestClient  # noqa: E402

from app import services  # noqa: E402
from app.db import OptOut, SessionLocal, WriteBack, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.tms import client as tms_mod  # noqa: E402
from app.tms.mock_server import MockTMS, create_app  # noqa: E402

START = "/api/eval/conversations"


@pytest.fixture()
def env():
    init_db()
    with SessionLocal() as db:           # other test files share this database; start with nobody opted out
        db.query(OptOut).delete()
        db.commit()
    tms = MockTMS(seed=7, rate_limit=10_000)
    mock_http = TestClient(create_app(tms))
    key = mock_http.post("/v1/sandbox/tenants").json()["api_key"]

    def make(k=None):
        return tms_mod.TMSClient("http://testserver", k or key, http=mock_http, sleep=lambda s: None,
                                 bucket=tms_mod.TokenBucket(10_000),
                                 breaker=tms_mod.CircuitBreaker(threshold=10_000))
    services.tms_client = make
    with TestClient(app, raise_server_exceptions=False) as api:
        yield api, tms, key, mock_http


def awb_of(tms):
    return tms.ndrs[0]["awb"]


def is_json_error(r, status):
    assert r.status_code == status, (r.status_code, r.text)
    assert r.headers["content-type"].startswith("application/json"), r.headers["content-type"]
    body = r.json()
    assert isinstance(body.get("error"), dict) and body["error"]["code"] and body["error"]["message"]
    assert isinstance(body.get("detail"), str)
    return body


# ---------------------------------------------------------------- what the TMS says

def test_unknown_awb_is_404_not_found(env):
    api, tms, key, _ = env
    body = is_json_error(api.post(START, json={"awb": "NOPE0000000", "tms_api_key": key}), 404)
    assert body["error"]["code"] == "NDR_NOT_FOUND"


def test_unknown_awb_does_not_scan_the_whole_feed(env):
    api, tms, key, _ = env
    calls = []
    real = services.tms_client

    def counting(k=None):
        c = real(k)
        orig = c._request
        c._request = lambda *a, **kw: (calls.append(a[1]), orig(*a, **kw))[1]
        return c
    services.tms_client = counting
    api.post(START, json={"awb": "NOPE0000000", "tms_api_key": key})
    assert len(calls) <= 2, calls          # GET /v1/ndr?awb= and GET /v1/shipments/{awb}, nothing more


def test_bad_key_is_401(env):
    api, tms, _, _ = env
    body = is_json_error(api.post(START, json={"awb": awb_of(tms), "tms_api_key": "sk_test_wrong"}), 401)
    assert body["error"]["code"] == "TMS_UNAUTHORIZED"


def test_bad_key_never_starts_from_a_cached_copy(env):
    api, tms, key, _ = env
    awb = awb_of(tms)
    assert api.post(START, json={"awb": awb, "tms_api_key": key}).status_code == 200   # now cached
    is_json_error(api.post(START, json={"awb": awb, "tms_api_key": "sk_test_wrong"}), 401)


def test_tms_down_is_503_with_retry_after(env):
    api, tms, key, _ = env
    tms.fail_rate = 1.0
    r = api.post(START, json={"awb": "NOPE0000001", "tms_api_key": key})
    body = is_json_error(r, 503)
    assert body["error"]["code"] == "TMS_UNAVAILABLE" and r.headers.get("retry-after")


def test_tms_down_but_ndr_seen_before_still_starts(env):
    api, tms, key, _ = env
    awb = awb_of(tms)
    assert api.post(START, json={"awb": awb, "tms_api_key": key}).status_code == 200
    tms.fail_rate = 1.0
    assert api.post(START, json={"awb": awb, "tms_api_key": key}).status_code == 200


def test_tms_rate_limit_is_503_and_fast(env):
    api, tms, key, _ = env
    tms.rate_limit = 0                       # every call answered 429
    r = api.post(START, json={"awb": "NEVERSEEN429", "tms_api_key": key})
    is_json_error(r, 503)


def test_open_breaker_is_503(env):
    api, tms, key, mock_http = env
    br = tms_mod.CircuitBreaker(threshold=1, cooldown=999)
    br.record(False)
    services.tms_client = lambda k=None: tms_mod.TMSClient(
        "http://testserver", k or key, http=mock_http, sleep=lambda s: None,
        bucket=tms_mod.TokenBucket(10_000), breaker=br)
    is_json_error(api.post(START, json={"awb": "NEVERSEENBRK", "tms_api_key": key}), 503)


def test_tms_answers_garbage_is_still_json(env):
    api, tms, key, _ = env

    class Weird:
        headers: dict = {}

        def request(self, *a, **kw):
            import httpx
            return httpx.Response(200, text="<html>not json</html>", request=httpx.Request("GET", "http://x"))
    services.tms_client = lambda k=None: tms_mod.TMSClient("http://x", k or key, http=Weird(), sleep=lambda s: None,
                                                           bucket=tms_mod.TokenBucket(10_000),
                                                           breaker=tms_mod.CircuitBreaker(threshold=10_000))
    r = api.post(START, json={"awb": "AWB1", "tms_api_key": key})
    assert r.status_code in (404, 503) and r.headers["content-type"].startswith("application/json")


# ---------------------------------------------------------------- what the caller sends

@pytest.mark.parametrize("payload", [
    {}, {"awb": "X"}, {"tms_api_key": "k"}, {"awb": "", "tms_api_key": "k"}, {"awb": "   ", "tms_api_key": "k"},
    {"awb": "X", "tms_api_key": ""}, {"awb": None, "tms_api_key": "k"}, {"awb": 123, "tms_api_key": "k"},
    {"awb": ["X"], "tms_api_key": "k"}, {"awb": "X" * 500, "tms_api_key": "k"}, [], "just text", 42,
])
def test_bad_start_bodies_are_422(env, payload):
    api, *_ = env
    body = is_json_error(api.post(START, json=payload), 422)
    assert body["error"]["code"] == "INVALID_REQUEST"


def test_start_with_no_body_or_not_json_is_422(env):
    api, *_ = env
    is_json_error(api.post(START), 422)
    is_json_error(api.post(START, content=b"awb=X&tms_api_key=k",
                           headers={"content-type": "application/x-www-form-urlencoded"}), 422)
    is_json_error(api.post(START, content=b"{not json", headers={"content-type": "application/json"}), 422)


def test_awb_with_spaces_around_it_still_works(env):
    api, tms, key, _ = env
    r = api.post(START, json={"awb": f"  {awb_of(tms)} ", "tms_api_key": f" {key} "})
    assert r.status_code == 200, r.text


def test_extra_fields_are_ignored(env):
    api, tms, key, _ = env
    r = api.post(START, json={"awb": awb_of(tms), "tms_api_key": key, "brand": "anything", "x": 1})
    assert r.status_code == 200


@pytest.mark.parametrize("payload", [{}, {"text": None}, {"text": ""}, {"text": "   "}, {"text": 5},
                                     {"text": "a" * 5000}, {"msg": "hi"}, []])
def test_bad_message_bodies_are_422(env, payload):
    api, tms, key, _ = env
    cid = api.post(START, json={"awb": awb_of(tms), "tms_api_key": key}).json()["conversation_id"]
    is_json_error(api.post(f"{START}/{cid}/messages", json=payload), 422)


def test_unknown_conversation_is_404_json(env):
    api, *_ = env
    body = is_json_error(api.post(f"{START}/doesnotexist/messages", json={"text": "hi"}), 404)
    assert body["error"]["code"] == "CONVERSATION_NOT_FOUND"


@pytest.mark.parametrize("method,path", [("GET", START), ("PUT", START), ("DELETE", START),
                                         ("GET", f"{START}/abc/messages"), ("PATCH", f"{START}/abc/messages")])
def test_wrong_method_is_405_json(env, method, path):
    api, *_ = env
    is_json_error(api.request(method, path), 405)


def test_unknown_api_path_is_404_json(env):
    api, *_ = env
    is_json_error(api.post("/api/eval/nothing-here", json={}), 404)
    is_json_error(api.get("/api/nope", headers={"accept": "text/html"}), 404)


def test_unexpected_crash_is_500_json(env, monkeypatch):
    api, tms, key, _ = env

    def boom(*a, **kw):
        raise RuntimeError("boom")
    monkeypatch.setattr(services, "eval_start", boom)
    body = is_json_error(api.post(START, json={"awb": awb_of(tms), "tms_api_key": key}), 500)
    assert "boom" not in body["detail"]


def test_message_to_finished_conversation_still_answers(env):
    api, tms, key, _ = env
    awb = tms.ndrs[-1]["awb"]                 # STOP opts this customer out for good, so keep it apart
    cid = api.post(START, json={"awb": awb, "tms_api_key": key}).json()["conversation_id"]
    for t in ["STOP", "hello?", "deliver tomorrow", "STOP"]:
        r = api.post(f"{START}/{cid}/messages", json={"text": t})
        assert r.status_code == 200 and set(r.json()) == {"messages"}


# ---------------------------------------------------------------- repeats and load

def test_same_awb_twice_gives_two_working_conversations(env):
    api, tms, key, _ = env
    awb = awb_of(tms)
    a = api.post(START, json={"awb": awb, "tms_api_key": key}).json()
    b = api.post(START, json={"awb": awb, "tms_api_key": key}).json()
    assert a["conversation_id"] != b["conversation_id"] and a["messages"] and b["messages"]
    for cid in (a["conversation_id"], b["conversation_id"]):
        assert api.post(f"{START}/{cid}/messages", json={"text": "hi"}).status_code == 200


def test_same_message_twice_writes_once(env):
    api, tms, key, _ = env
    awb = next(n["awb"] for n in tms.ndrs if n["reason_code"] == "COD_NOT_READY")
    cid = api.post(START, json={"awb": awb, "tms_api_key": key}).json()["conversation_id"]
    api.post(f"{START}/{cid}/messages", json={"text": "UPI link bhej do, abhi pay karta hoon"})
    for _ in range(3):
        assert api.post(f"{START}/{cid}/messages", json={"text": "Haan sahi hai"}).status_code == 200
    assert len([w for w in tms.writes if w["awb"] == awb]) <= 1     # 0 if another test file already wrote it
    with SessionLocal() as db:
        assert db.query(WriteBack).filter(WriteBack.awb == awb, WriteBack.action == "prepaid").count() == 1


def test_parallel_starts_and_messages_all_answer(env):
    api, tms, key, _ = env
    awbs = [n["awb"] for n in tms.ndrs[:6]] + ["NOPE1", "NOPE2"]
    out, lock = [], threading.Lock()

    def run(awb):
        r = api.post(START, json={"awb": awb, "tms_api_key": key})
        res = [r.status_code]
        if r.status_code == 200:
            cid = r.json()["conversation_id"]
            res.append(api.post(f"{START}/{cid}/messages", json={"text": "kal subah"}).status_code)
        with lock:
            out.append((awb, res))
    ts = [threading.Thread(target=run, args=(a,)) for a in awbs]
    [t.start() for t in ts]
    [t.join() for t in ts]
    got = dict(out)
    assert all(got[a] == [200, 200] for a in awbs[:6]), got
    assert got["NOPE1"] == [404] and got["NOPE2"] == [404]


def test_replay_of_the_checkers_calls_on_27_dec(env):
    """10 starts in ~50 s that the TMS refused (bad key or unknown AWB), then one good start and a message."""
    api, tms, key, _ = env
    for i in range(10):
        bad = {"awb": f"DLVUNKNOWN{i:04d}", "tms_api_key": key} if i % 2 else \
              {"awb": awb_of(tms), "tms_api_key": "sk_test_not_yet_valid"}
        r = api.post(START, json=bad)
        assert r.status_code in (401, 404) and r.headers["content-type"].startswith("application/json")
    r = api.post(START, json={"awb": awb_of(tms), "tms_api_key": key})
    assert r.status_code == 200
    cid = r.json()["conversation_id"]
    r = api.post(f"{START}/{cid}/messages", json={"text": "hello"})
    assert r.status_code == 200 and r.json()["messages"]


# ---------------------------------------------------------------- the other public endpoints

def test_webhook_bad_token_and_bad_body(env):
    api, *_ = env
    r = api.post("/api/webhooks/tms/wrong-token", json={"awb": "X"})
    assert r.status_code in (401, 403, 404) and r.headers["content-type"].startswith("application/json")
    r = api.post("/api/webhooks/tms/wrong-token", content=b"{bad", headers={"content-type": "application/json"})
    assert r.status_code in (401, 403, 404, 422) and r.headers["content-type"].startswith("application/json")


def test_healthz_and_metrics_are_json(env):
    api, *_ = env
    assert api.get("/healthz").status_code == 200
    r = api.get("/api/metrics")
    is_json_error(r, 401)
