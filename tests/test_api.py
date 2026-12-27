"""End-to-end through HTTP: the exact test-hook shapes, write-back, takeover, outbox."""
import os
import tempfile

import pytest

os.environ["DATABASE_URL"] = "sqlite:///" + tempfile.mktemp(suffix=".db")
os.environ["LLM_PROVIDER"] = "mock"
os.environ["BACKGROUND_TICK_SECONDS"] = "0"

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


def _voice_conv(api, tms, key, reason="CUSTOMER_NOT_REACHABLE", k=21):
    from app.db import WriteBack
    from app.db import SessionLocal as S
    with S() as db:
        written = {w.awb for w in db.query(WriteBack).all()}
    awb = [n["awb"] for n in tms.ndrs if n["reason_code"] == reason and n["awb"] not in written][k]
    return api.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key}).json()["conversation_id"], awb


def _silence(cid, minutes):
    from datetime import timedelta
    from app.db import Conversation, SessionLocal
    with SessionLocal() as db:
        last = db.get(Conversation, cid).last_bot_at
    return services.tick(now=last + timedelta(minutes=minutes), poll=False, respect_quiet=False)


def test_no_reply_gets_one_reminder_one_call_then_the_desk(env):
    api, tms, key = env
    from app.db import Conversation, Event, SessionLocal
    cid, awb = _voice_conv(api, tms, key)
    def kinds_now():
        with SessionLocal() as db:
            return [e.kind for e in db.query(Event).filter(Event.conversation_id == cid)]
    _silence(cid, 61)
    assert kinds_now().count("reminder_sent") == 1 and "voice_call_placed" not in kinds_now()
    _silence(cid, 61)
    assert kinds_now().count("voice_call_placed") == 1 and "handed_to_desk" not in kinds_now()
    _silence(cid, 61)
    with SessionLocal() as db:
        c = db.get(Conversation, cid)
        kinds = [e.kind for e in db.query(Event).filter(Event.conversation_id == cid)]
    assert c.status == "handed_off" and c.outcome == "no_reply"
    assert kinds.count("reminder_sent") == 1 and kinds.count("voice_call_placed") == 1


def test_voice_keypad_books_through_the_same_read_back(env):
    api, tms, key = env
    from app.db import Conversation, SessionLocal
    cid, awb = _voice_conv(api, tms, key, k=22)
    _silence(cid, 61); _silence(cid, 61)
    with SessionLocal() as db:
        token = db.get(Conversation, cid).token
    assert api.get(f"/c/{token}/messages").json()["ringing"] is True
    v = api.post(f"/call/{token}/answer").json()
    assert "2" in v["keys"] and v["voice"].endswith("-IN")
    r = api.post(f"/call/{token}/press", json={"digit": "2"}).json()
    assert r["keys"] == ["1", "2"] and not tms.reattempts_for(awb)       # read back first, nothing written
    assert ("शाम" in r["menu"] or "evening" in r["menu"].lower())                        # the call says what 1 confirms (date, slot)
    r = api.post(f"/call/{token}/press", json={"digit": "1"}).json()
    assert r["done"] and len(tms.reattempts_for(awb)) == 1
    assert tms.reattempts_for(awb)[0]["body"]["slot"] == "evening"
    assert api.post(f"/call/{token}/press", json={"digit": "1"}).status_code == 400


def test_voice_keypad_9_opts_out(env):
    api, tms, key = env
    from app.db import Conversation, SessionLocal
    cid, awb = _voice_conv(api, tms, key, k=23)
    _silence(cid, 61); _silence(cid, 61)
    with SessionLocal() as db:
        token = db.get(Conversation, cid).token
    api.post(f"/call/{token}/answer")
    r = api.post(f"/call/{token}/press", json={"digit": "9"}).json()
    assert r["done"] and awb in tms.opted_out


def test_poller_starts_new_ndrs_once_and_respects_the_cap(env, monkeypatch):
    api, tms, key = env
    from app import config
    from app.db import Conversation, SessionLocal
    monkeypatch.setattr(config, "TMS_API_KEY", key)
    monkeypatch.setattr(config, "POLL_MAX_NEW", 7)
    with SessionLocal() as db:
        before = db.query(Conversation).filter(Conversation.channel == "web").count()
    assert services.poll_tms() == 7
    services.poll_tms()
    with SessionLocal() as db:
        web = db.query(Conversation).filter(Conversation.channel == "web").all()
    assert len(web) - before == 14 and len({c.ndr_id for c in web}) == len(web)


def test_webhook_starts_the_conversation_and_ignores_repeats(env, monkeypatch):
    api, tms, key = env
    from app import config
    monkeypatch.setattr(config, "CRON_TOKEN", "t0k")
    monkeypatch.setattr(config, "TMS_API_KEY", key)
    ndr = tms.ndrs[1999]
    assert api.post("/api/webhooks/tms/nope", json={}).status_code == 403
    r = api.post("/api/webhooks/tms/t0k", json={"event": "ndr.created", "data": {"awb": ndr["awb"]}})
    assert r.status_code == 200 and r.json()["started"] == 1
    r = api.post("/api/webhooks/tms/t0k", json={"event": "ndr.created", "data": ndr})
    assert r.json()["started"] == 0


def test_sample_day_fills_the_console_with_a_believable_shift(env):
    api, tms, key = env
    from app.seed import seed_sample_day
    from app.db import Conversation, SessionLocal
    from app.tms.demo import DEMO_KEY, demo_client
    mocked = services.tms_client
    services.tms_client = lambda k=None: demo_client() if k == DEMO_KEY else mocked(k)
    made = seed_sample_day(n=12, seed=3)
    assert made == 12 and seed_sample_day(n=12) == 0               # only once
    with SessionLocal() as db:
        sample = db.query(Conversation).filter(Conversation.channel == "sample").all()
    assert {c.status for c in sample} & {"resolved"} and all(c.first_contact_at for c in sample)
    api.post("/login", data={"username": "ritu", "password": "demo-ritu"})
    html = api.get("/console?channel=sample").text
    assert "Rescued" in html and "Time to resolve" in html and "sample" in html
    cid = sample[0].id
    assert api.get(f"/console/c/{cid}").status_code == 200


def test_pages_a_judge_opens(env):
    """Landing, login, demo chat, dead links and the console all render with plain labels and a way back."""
    api, _, _ = env
    home = api.get("/").text
    assert "Courier couldn&#39;t find the address" in home or "Courier couldn't find the address" in home
    assert "CUSTOMER_NOT_REACHABLE</option>" not in home and "demo-ritu" in home and "github.com/" in home
    r = api.post("/demo/start", data={"reason": "ADDRESS_ISSUE", "lang": "hi"}, follow_redirects=False)
    chat = api.get(r.headers["location"]).text
    assert 'id="chips-confirm"' in chat and "Watch it in the ops console" in chat and "Demo home" in chat
    # a dead chat link is a page with a way back, not raw JSON, for a browser
    dead = api.get("/c/nope", headers={"accept": "text/html"})
    assert dead.status_code == 404 and "Start a new demo chat" in dead.text
    assert api.get("/c/nope/messages").headers["content-type"].startswith("application/json")
    # a console link opened while logged out comes back to that page after login
    r = api.get("/console/metrics", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login?next=/console/metrics"
    r = api.post("/login", data={"username": "fatima", "password": "demo-fatima", "next": "/console/metrics"},
                 follow_redirects=False)
    assert r.headers["location"] == "/console/metrics"
    assert api.get("/login", follow_redirects=False).headers["location"] == "/console"
    m = api.get("/console/metrics").text
    assert "Pilot metrics" in m and "Demo chats" in m


def test_login_never_redirects_off_site(env):
    api, _, _ = env
    for bad in ["https://evil.example", "//evil.example", "/\\evil.example", "/login", ""]:
        r = api.post("/login", data={"username": "ritu", "password": "demo-ritu", "next": bad}, follow_redirects=False)
        assert r.headers["location"] == "/console", bad
