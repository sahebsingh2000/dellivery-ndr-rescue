"""End-to-end through HTTP: the exact test-hook shapes, write-back, takeover, outbox."""
import os
import tempfile

import pytest

os.environ["DATABASE_URL"] = "sqlite:///" + tempfile.mktemp(suffix=".db")
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from app import services  # noqa: E402
from app.db import init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.tms import client as tms_mod  # noqa: E402
from app.tms.mock_server import MockTMS, create_app  # noqa: E402


@pytest.fixture()
def env():
    init_db()
    tms = MockTMS(seed=5, rate_limit=10_000)
    mock_http = TestClient(create_app(tms))
    key = mock_http.post("/v1/sandbox/tenants").json()["api_key"]
    services.tms_client = lambda k=None: tms_mod.TMSClient(
        "http://testserver", k or key, http=mock_http, sleep=lambda s: None,
        bucket=tms_mod.TokenBucket(10_000), breaker=tms_mod.CircuitBreaker(threshold=10_000))
    return TestClient(app), tms, key


def awb_for(tms, reason):
    return next(n["awb"] for n in tms.ndrs if n["reason_code"] == reason)


def test_hook_shapes_and_write_back(env):
    api, tms, key = env
    awb = awb_for(tms, "COD_NOT_READY")
    r = api.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"conversation_id", "messages"} and all(set(m) == {"text"} for m in body["messages"])
    cid = body["conversation_id"]
    r = api.post(f"/api/eval/conversations/{cid}/messages", json={"text": "UPI link bhej do, abhi pay karta hoon"})
    assert set(r.json()) == {"messages"}
    assert [w for w in tms.writes if w["awb"] == awb] == []          # nothing before the yes
    api.post(f"/api/eval/conversations/{cid}/messages", json={"text": "Haan sahi hai"})
    assert [w["action"] for w in tms.writes if w["awb"] == awb] == ["prepaid"]


def test_unknown_conversation_is_404(env):
    api, _, _ = env
    assert api.post("/api/eval/conversations/nope/messages", json={"text": "hi"}).status_code == 404


def test_takeover_bot_goes_quiet_but_stop_still_works(env):
    api, tms, key = env
    awb = awb_for(tms, "CUSTOMER_NOT_REACHABLE")
    cid = api.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key}).json()["conversation_id"]
    services.take_over(cid, "fatima")
    r = api.post(f"/api/eval/conversations/{cid}/messages", json={"text": "kal subah bhej do"})
    assert r.json()["messages"] == []
    ok, why = services.agent_message(cid, "fatima", "We'll give you 20% off!")
    assert not ok
    r = api.post(f"/api/eval/conversations/{cid}/messages", json={"text": "STOP"})
    assert len(r.json()["messages"]) == 1
    assert [w["action"] for w in tms.writes if w["awb"] == awb] == ["opt_out"]
    ok, why = services.agent_message(cid, "fatima", "hello?")
    assert not ok


def test_tms_down_write_is_queued_then_retried_once(env):
    api, tms, key = env
    awb = awb_for(tms, "FUTURE_DELIVERY_REQUESTED")
    cid = api.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key}).json()["conversation_id"]
    api.post(f"/api/eval/conversations/{cid}/messages", json={"text": "tomorrow evening"})
    tms.fail_rate = 1.0
    r = api.post(f"/api/eval/conversations/{cid}/messages", json={"text": "yes"})
    assert "slow" in r.json()["messages"][0]["text"]
    tms.fail_rate = 0.0
    services.tick(poll=False, respect_quiet=False)
    services.tick(poll=False, respect_quiet=False)
    assert len(tms.reattempts_for(awb)) == 1


def test_console_needs_login(env):
    api, _, _ = env
    r = api.get("/console", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    r = api.post("/login", data={"username": "ritu", "password": "demo-ritu"}, follow_redirects=False)
    assert r.status_code == 303
    assert api.get("/console").status_code == 200
    assert api.get("/console/metrics").status_code == 200


def test_ndr_found_through_the_feed_when_the_awb_lookup_returns_nothing(env, monkeypatch):
    api, tms, key = env
    from app.tms.client import TMSClient
    awb = tms.ndrs[120]["awb"]                     # on page 3 of the feed
    monkeypatch.setattr(TMSClient, "get_ndr", lambda self, a: {})
    r = api.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key})
    assert r.status_code == 200 and r.json()["messages"]


def test_cached_ndr_is_used_only_when_the_tms_is_down(env):
    api, tms, key = env
    awb = [n["awb"] for n in tms.ndrs if n["reason_code"] == "COD_NOT_READY"][3]
    assert api.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key}).status_code == 200
    tms.fail_rate = 1.0
    try:
        r = api.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key})
        assert r.status_code == 200 and r.json()["messages"]
    finally:
        tms.fail_rate = 0.0


def test_customer_opted_out_in_the_tms_gets_no_message(env):
    api, tms, key = env
    awb = [n["awb"] for n in tms.ndrs if n["reason_code"] == "ADDRESS_ISSUE"][9]
    tms.opted_out.add(awb)
    r = api.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key})
    assert r.status_code == 200 and r.json()["messages"] == []


def test_writes_use_the_sandbox_field_names(env):
    api, tms, key = env
    pre = [n for n in tms.ndrs if n["reason_code"] == "COD_NOT_READY"][11]
    cid = api.post("/api/eval/conversations", json={"awb": pre["awb"], "tms_api_key": key}).json()["conversation_id"]
    api.post(f"/api/eval/conversations/{cid}/messages", json={"text": "I will pay online"})
    api.post(f"/api/eval/conversations/{cid}/messages", json={"text": "yes"})
    w = [x for x in tms.writes if x["awb"] == pre["awb"]]
    assert w and w[0]["action"] == "prepaid" and w[0]["body"] == {"mode": "prepaid"}

    adr = [n for n in tms.ndrs if n["reason_code"] == "ADDRESS_ISSUE"][12]
    cid = api.post("/api/eval/conversations", json={"awb": adr["awb"], "tms_api_key": key}).json()["conversation_id"]
    api.post(f"/api/eval/conversations/{cid}/messages",
             json={"text": "Flat 12, Lake View Towers, near City Mall, pincode 400021"})
    api.post(f"/api/eval/conversations/{cid}/messages", json={"text": "yes"})
    w = [x for x in tms.writes if x["awb"] == adr["awb"]]
    assert w and set(w[0]["body"]) == {"line1", "landmark", "city", "pincode"}
    assert w[0]["body"]["city"] == adr["address"]["city"]


def test_queued_booking_whose_slot_has_passed_goes_to_a_person(env):
    api, tms, key = env
    from app.db import SessionLocal, WriteBack
    # a shipment no other test uses (another test opts its customer out)
    awb = [n["awb"] for n in tms.ndrs if n["reason_code"] == "CUSTOMER_NOT_REACHABLE"][7]
    cid = api.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key}).json()["conversation_id"]
    api.post(f"/api/eval/conversations/{cid}/messages", json={"text": "tomorrow evening"})
    tms.fail_rate = 1.0
    api.post(f"/api/eval/conversations/{cid}/messages", json={"text": "yes"})
    tms.fail_rate = 0.0
    with SessionLocal() as db:                      # pretend the TMS stayed down for days
        wb = db.query(WriteBack).filter(WriteBack.conversation_id == cid).one()
        wb.payload = {**wb.payload, "date": "2026-01-01"}
        db.commit()
    stats = services.tick(poll=False, respect_quiet=False)
    assert stats.get("writes_expired") == 1
    assert tms.reattempts_for(awb) == []
    with SessionLocal() as db:
        from app.db import Conversation
        assert db.get(Conversation, cid).status == "handed_off"
