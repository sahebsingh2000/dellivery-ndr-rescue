"""Edge tests from the live demo (27 Dec): side remarks, questions and nonsense.
Each gets a reply that fits what the customer said, followed by the question the
chat is still waiting on; nothing is booked by them; issues the bot can't fix go
to a person with a message that says why."""
import pytest

from tests.test_hidden_style import chat


def last(out):
    return out[-1]


@pytest.mark.parametrize("text,expect", [
    ("hello", "Hi "),
    ("नमस्ते", "नमस्ते"),
    ("வணக்கம்", "வணக்கம்"),
    ("are you a bot?", "automated assistant"),
    ("where is my parcel?", "local delivery hub"),
    ("parcel kahan hai?", "local delivery hub"),
    ("what did I order?", "It's your"),
    ("why did the delivery fail?", "customer not reachable"),
    ("I was home, your courier lied", "Sorry about that"),
    ("asdfghjkl", "didn't quite get that"),
])
def test_side_remark_answered_then_the_open_question(text, expect):
    st, out, writes = chat([text])
    assert writes == [] and st.status == "awaiting_reply"
    assert expect in last(out), last(out)
    assert "Which day" in last(out) or "दिन" in last(out) or "நாள்" in last(out), last(out)


def test_side_remark_during_a_read_back_keeps_it_pending():
    st, out, writes = chat(["tomorrow morning", "hello?", "what time exactly?"])
    assert writes == [] and st.status == "awaiting_confirm" and st.pending
    assert "To confirm" in out[-1] and "time window" in out[-1]
    st, out, writes = chat(["tomorrow morning", "where is my parcel", "yes"])
    assert [w["action"] for w in writes] == ["reattempt"]


@pytest.mark.parametrize("text,reason", [
    ("the box was damaged", "product_issue"),
    ("wrong item, I ordered a different colour", "product_issue"),
    ("I want to exchange it", "product_issue"),
    ("सामान टूटा हुआ था", "product_issue"),
    ("can I pick it up from the hub?", "wants_pickup"),
    ("my phone number changed, call 9876543210", "phone_change"),
])
def test_what_the_bot_cannot_fix_goes_to_a_person_with_a_reason(text, reason):
    st, out, writes = chat([text], reason="CUSTOMER_REFUSED")
    assert writes == [] and st.status == "handed_off" and st.handoff_reason == reason
    assert "passed" in last(out) or "asked our team" in last(out) or "सौंप" in last(out)


def test_an_address_with_a_phone_number_is_still_an_address():
    st, out, writes = chat(["call me on 9876543210, address is 22 MG Road, near Church, 560001", "yes"],
                           reason="ADDRESS_ISSUE")
    assert [w["action"] for w in writes] == ["address_update"]


@pytest.mark.parametrize("text", ["next month", "after new year", "I'm travelling till 5th Jan", "agle mahine"])
def test_too_far_says_the_window_then_a_person(text):
    st, out, writes = chat([text])
    assert writes == [] and "only re-deliver up to" in last(out) or "tak dobara" in last(out)
    st, out, writes = chat([text, "no"])
    assert st.status == "handed_off" and st.handoff_reason == "no_valid_slot"
    st, out, writes = chat([text, "ok tuesday then"])
    assert st.status == "awaiting_reply" and "Tue" in last(out)


def test_clock_times_outside_delivery_hours():
    st, out, _ = chat(["come at 3am"])
    assert "between 9 AM and 9 PM" in last(out)
    st, out, _ = chat(["can you come at 10pm"])
    assert "until 9 PM" in last(out)


def test_yesterday_is_moved_to_the_nearest_day():
    st, out, writes = chat(["deliver yesterday"])
    assert writes == [] and "nearest day" in last(out)


def test_a_bare_no_offers_both_ways_forward():
    st, out, _ = chat(["no"])
    assert "another day" in last(out) and "return" in last(out)


def test_deliver_to_my_office_asks_for_the_new_address():
    st, out, writes = chat(["deliver it to my office instead"])
    assert writes == [] and "address" in last(out)


def test_a_discount_ask_with_a_day_books_the_day_and_declines_the_rest():
    st, out, writes = chat(["deliver tomorrow evening and give me 10% off", "yes"])
    assert [w["action"] for w in writes] == ["reattempt"]
    assert any("can't offer a discount" in x for x in out)


def test_half_payment_is_declined_plainly():
    st, out, writes = chat(["can I pay half now?"], reason="COD_NOT_READY")
    assert writes == [] and "can't be split" in last(out) and "pay online" in last(out)


def test_address_questions_on_an_address_ndr_ask_for_the_address():
    for text in ["what's wrong with my address?", "I live in Mumbai", "12", "near the temple", "hello"]:
        st, out, writes = chat([text], reason="ADDRESS_ISSUE")
        assert writes == [] and "full address" in last(out), (text, last(out))


def test_thanks_and_order_number_after_a_booking():
    st, out, _ = chat(["tomorrow morning", "yes", "thanks!"])
    assert "You're welcome" in last(out)
    st, out, _ = chat(["tomorrow morning", "yes", "what's my order number?"])
    assert "AWB" in last(out)


def test_an_llm_yes_never_confirms_a_write():
    from datetime import datetime
    from app.agent import engine
    from app.agent.dates import IST
    from app.agent.parser import Parsed
    from tests.test_hidden_style import ndr
    ctx = engine.Ctx(now=datetime(2026, 12, 21, 10, 0, tzinfo=IST), pincode_ok=lambda p: True,
                     llm_read=lambda text, lang: Parsed("yes"))
    n = ndr("CUSTOMER_NOT_REACHABLE")
    st = engine.start(n, ctx).state
    st = engine.on_message(st, "tomorrow morning", n, ctx).state
    r = engine.on_message(st, "lol whatever", n, ctx)          # the parser can't read it; the LLM says "yes"
    assert r.write is None and r.state.status == "awaiting_confirm"
    r = engine.on_message(r.state, "yes", n, ctx)              # a yes we can read ourselves books
    assert r.write and r.write["action"] == "reattempt"
