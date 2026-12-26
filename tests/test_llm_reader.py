"""The LLM fallback, with the network faked: Gemini set-up from one variable,
masked input, strict output, and a safe stop on quota errors."""
import json

import httpx
import pytest

from app.agent import llm


class FakeResp:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body or {}
        self.request = httpx.Request("POST", "https://x")

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("err", request=self.request, response=self)


def answer(obj, fenced=False):
    text = json.dumps(obj)
    if fenced:
        text = "```json\n" + text + "\n```"
    return FakeResp(200, {"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": 120, "completion_tokens": 20}})


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    return llm.LLMReader()


def test_one_variable_sets_up_gemini(gemini):
    assert gemini.provider == "gemini" and gemini.base_url == llm.GEMINI_BASE and gemini.active


def test_text_is_masked_and_output_validated(gemini, monkeypatch):
    sent = {}

    def post(url, headers, json, timeout):
        sent.update(json)
        return answer({"intent": "reattempt", "day_offset": None, "weekday": 0, "slot": "evening"}, fenced=True)
    monkeypatch.setattr(llm.httpx, "post", post)
    p = gemini("Asha here, call 9876543210, come monday after office", "en", known_pii=["Asha"])
    user = sent["messages"][1]["content"]
    assert "Asha" not in user and "9876543210" not in user
    assert (p.intent, p.weekday, p.slot) == ("reattempt", 0, "evening")
    assert gemini.usage[-1].cost_inr > 0


def test_made_up_intent_or_values_are_dropped(gemini, monkeypatch):
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: answer({"intent": "give_refund", "slot": "midnight"}))
    assert gemini("anything", "en") is None
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: answer({"intent": "reattempt", "day_offset": 9, "slot": "night"}))
    assert gemini("anything", "en").intent == "want_delivery"


def test_quota_error_rests_the_llm_and_rules_carry_on(gemini, monkeypatch):
    calls = []

    def post(*a, **k):
        calls.append(1)
        return FakeResp(429)
    monkeypatch.setattr(llm.httpx, "post", post)
    assert gemini("hello", "en") is None
    assert gemini("hello again", "en") is None
    # Each model was tried once, then the reader rests: the second message did not wait on the LLM.
    assert len(calls) == len(llm.GEMINI_MODELS) and "429" in gemini.last_error


def test_unknown_model_falls_back_to_the_next(gemini, monkeypatch):
    tried = []

    def post(url, headers, json, timeout):
        tried.append(json["model"])
        return FakeResp(404) if json["model"] == llm.GEMINI_MODELS[0] else answer({"intent": "yes"})
    monkeypatch.setattr(llm.httpx, "post", post)
    assert gemini("ok", "en").intent == "yes"
    assert tried[:2] == llm.GEMINI_MODELS[:2] and gemini.model == llm.GEMINI_MODELS[1]


def test_busy_model_hands_over_to_the_next(gemini, monkeypatch):
    def post(url, headers, json, timeout):
        return FakeResp(503) if json["model"] == llm.GEMINI_MODELS[0] else answer({"intent": "rto"})
    monkeypatch.setattr(llm.httpx, "post", post)
    assert gemini("nahi chahiye", "hinglish").intent == "rto"
    assert gemini.model == llm.GEMINI_MODELS[1] and gemini.cooldown_until == 0.0


def test_slow_model_hands_over_to_the_next(gemini, monkeypatch):
    def post(url, headers, json, timeout):
        if json["model"] == llm.GEMINI_MODELS[0]:
            raise llm.httpx.ReadTimeout("slow")
        return answer({"intent": "yes"})
    monkeypatch.setattr(llm.httpx, "post", post)
    assert gemini("theek hai", "hinglish").intent == "yes" and gemini.model == llm.GEMINI_MODELS[1]


def test_no_key_means_mock(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    assert llm.LLMReader().provider == "mock"
