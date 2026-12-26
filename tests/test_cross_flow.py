"""Replies that jump between flows. The courier couldn't find the address, so a
"deliver tomorrow" must not book the same wrong address again; a day asked for
before or with a new address is kept and booked after it; nothing asks for cash
once the order is paid online. Found by hand on the live app (27 Dec)."""
import pytest

from tests.test_hidden_style import chat

ADDR = "Flat 12B, Sunrise Apartments, near Big Bazaar, 560034"


@pytest.mark.parametrize("ask", ["deliver tomorrow", "deliver tomorrow evening", "kal shaam ko de do",
                                 "कल शाम को भेज दो", "நாளை மாலை", "asap", "any time tomorrow"])
def test_address_issue_never_rebooks_the_wrong_address(ask):
    st, out, writes = chat([ask, "yes"], reason="ADDRESS_ISSUE")
    assert writes == [], out
    assert st.wanted_slot, "the day they asked for is kept"


def test_day_first_then_address_books_both_in_order():
    st, out, writes = chat(["deliver tomorrow evening", ADDR, "yes", "yes"], reason="ADDRESS_ISSUE")
    assert [w["action"] for w in writes] == ["address_update", "reattempt"], out
    assert (writes[1]["date"], writes[1]["slot"]) == ("2026-12-22", "evening")
    assert st.outcome == "address_update" and st.status == "resolved"


def test_day_during_the_address_read_back_keeps_the_address():
    st, out, writes = chat([ADDR, "deliver tomorrow morning", "yes", "yes"], reason="ADDRESS_ISSUE")
    assert [w["action"] for w in writes] == ["address_update", "reattempt"], out
    assert writes[0]["line1"].startswith("Flat 12B") and writes[1]["slot"] == "morning"


def test_partial_address_is_kept_when_a_day_comes_in():
    st, out, writes = chat(["Flat 12B, Sunrise Apartments", "tomorrow evening", "near Big Bazaar", "560034",
                            "yes", "yes"], reason="ADDRESS_ISSUE")
    assert [w["action"] for w in writes] == ["address_update", "reattempt"], out
    assert writes[0]["line1"] == "Flat 12B, Sunrise Apartments"


def test_deliver_tomorrow_to_a_new_address_in_one_message():
    st, out, writes = chat(["deliver tomorrow evening to " + ADDR, "yes", "yes"], reason="ADDRESS_ISSUE")
    assert [w["action"] for w in writes] == ["address_update", "reattempt"], out
    assert writes[1]["slot"] == "evening"


@pytest.mark.parametrize("ok,lang_word", [
    ("my address is correct, courier didn't call", "courier"),
    ("address sahi hai", "courier"),
    ("पता सही है", "कूरियर"),
    ("முகவரி சரி", "கூரியர்"),
])
def test_address_is_correct_keeps_it_and_asks_for_a_day(ok, lang_word):
    st, out, writes = chat([ok, "tomorrow evening", "yes"], reason="ADDRESS_ISSUE")
    assert [w["action"] for w in writes] == ["reattempt"], out
    assert any(lang_word in m for m in out[1:3]), out


def test_address_is_correct_with_a_day_in_the_same_message():
    st, out, writes = chat(["पता सही है, कल सुबह भेज दो", "हाँ"], reason="ADDRESS_ISSUE")
    assert [(w["action"], w["slot"]) for w in writes] == [("reattempt", "morning")], out


def test_address_is_correct_after_asking_for_a_day_books_that_day():
    st, out, writes = chat(["deliver tomorrow evening", "address is correct", "yes"], reason="ADDRESS_ISSUE")
    assert [(w["action"], w["slot"]) for w in writes] == [("reattempt", "evening")], out


def test_saying_the_address_is_wrong_asks_for_it():
    st, out, writes = chat(["the address is wrong", "Flat 4, Rose Villa, near SBI ATM, 400013", "yes"],
                           reason="CUSTOMER_NOT_REACHABLE")
    assert [w["action"] for w in writes] == ["address_update"], out
    assert "correct address" in out[1]


def test_slot_read_back_then_new_address_books_both():
    st, out, writes = chat(["tomorrow evening", "my address is Flat 9 Lake View near the lake 560034", "yes", "yes"],
                           reason="COD_NOT_READY")
    assert [w["action"] for w in writes] == ["address_update", "reattempt"], out


def test_day_after_paying_online_needs_no_cash():
    st, out, writes = chat(["pay online", "yes", "deliver tomorrow evening", "yes"], reason="COD_NOT_READY")
    assert [w["action"] for w in writes] == ["prepaid", "reattempt"], out
    assert "ready" not in out[-1] and st.outcome == "prepaid", out


def test_change_address_to_strips_the_words():
    st, out, writes = chat(["change address to Flat 9 Lake View near the lake 560034", "yes"],
                           reason="FUTURE_DELIVERY_REQUESTED")
    assert writes[0]["line1"] == "Flat 9 Lake View", writes


def test_a_changed_booking_still_goes_to_a_person():
    st, out, writes = chat(["tomorrow evening", "yes", "actually make it Wednesday morning"])
    assert [w["action"] for w in writes] == ["reattempt"] and st.status == "handed_off"


def test_return_still_works_from_the_address_first_question():
    st, out, writes = chat(["deliver tomorrow", "forget it, return it", "yes"], reason="ADDRESS_ISSUE")
    assert [w["action"] for w in writes] == ["rto"], out


def test_anger_after_a_booking_then_a_new_day_goes_to_a_person():
    st, out, writes = chat(["any time tomorrow", "ok", "useless courier", "day after tomorrow", "haan"],
                           reason="COD_NOT_READY")
    assert [w["action"] for w in writes] == ["reattempt"], out
    assert st.status == "handed_off" and st.outcome == "reattempt"


def test_asap_after_a_time_of_day_picks_the_first_open_day():
    st, out, writes = chat(["morning", "asap", "yes"], reason="FUTURE_DELIVERY_REQUESTED")
    assert [(w["date"], w["slot"]) for w in writes] == [("2026-12-22", "morning")], out   # Monday 11 AM: morning gone


def test_paying_online_twice_writes_once():
    st, out, writes = chat(["pay online", "yes", "actually make it morning", "pay online", "yes"], reason="COD_NOT_READY")
    assert [w["action"] for w in writes].count("prepaid") == 1, out


def test_a_second_new_address_goes_to_a_person():
    st, out, writes = chat(["Flat 4, Rose Villa, near SBI ATM, 400013", "yes",
                            "change address to House 7, MG Road, near Metro, 110016"], reason="ADDRESS_ISSUE")
    assert [w["action"] for w in writes] == ["address_update"] and st.status == "handed_off", out


def test_same_question_three_times_goes_to_a_person():
    st, out, writes = chat(["morning", "tomorrow evening", "day after tomorrow"], reason="ADDRESS_ISSUE")
    assert writes == [] and st.status == "handed_off" and st.handoff_reason == "going_in_circles", out
