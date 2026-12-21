"""Re-attempt date rules, computed in code (never by the LLM).

Dellivery's rules: a re-attempt can be today up to 3 days ahead, never on a
Sunday, in one of three slots. A slot today is only offered if it has not
started yet, so the courier app gets it before the run.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
MAX_DAYS_AHEAD = 3
SLOTS = ("morning", "afternoon", "evening")
SLOT_START = {"morning": time(9, 0), "afternoon": time(13, 0), "evening": time(17, 0)}
SLOT_LABEL = {"morning": "9 AM to 1 PM", "afternoon": "1 PM to 5 PM", "evening": "5 PM to 9 PM"}


def now_ist() -> datetime:
    return datetime.now(IST)


@dataclass
class SlotCheck:
    ok: bool
    day: date | None = None
    reason: str | None = None          # "sunday" | "too_far" | "past" | "slot_passed"
    suggestion: tuple[date, str] | None = None  # nearest valid (date, slot)


def is_valid(day: date, slot: str, now: datetime) -> bool:
    today = now.astimezone(IST).date()
    offset = (day - today).days
    if offset < 0 or offset > MAX_DAYS_AHEAD or day.weekday() == 6:
        return False
    if offset == 0:
        start = datetime.combine(day, SLOT_START[slot], IST)
        return now < start
    return True


def next_valid(now: datetime, after: date | None = None, slot: str | None = None):
    """First valid (date, slot) at or after `after`, preferring `slot`."""
    today = now.astimezone(IST).date()
    start = max(after or today, today)
    for i in range(0, MAX_DAYS_AHEAD + 1):
        d = start + timedelta(days=i)
        slots = [slot] + [s for s in SLOTS if s != slot] if slot else list(SLOTS)
        for s in slots:
            if is_valid(d, s, now):
                return d, s
    return None


def check(day_offset: int, slot: str, now: datetime) -> SlotCheck:
    today = now.astimezone(IST).date()
    day = today + timedelta(days=day_offset)
    if day_offset < 0:
        return SlotCheck(False, day, "past", next_valid(now, slot=slot))
    if day_offset > MAX_DAYS_AHEAD:
        # Offer the latest day we can do, keeping their slot.
        latest = None
        for i in range(MAX_DAYS_AHEAD, -1, -1):
            d = today + timedelta(days=i)
            if is_valid(d, slot, now):
                latest = (d, slot)
                break
        return SlotCheck(False, day, "too_far", latest)
    if day.weekday() == 6:
        return SlotCheck(False, day, "sunday", next_valid(now, after=day + timedelta(days=1), slot=slot))
    if not is_valid(day, slot, now):
        return SlotCheck(False, day, "slot_passed", next_valid(now, after=day, slot=slot))
    return SlotCheck(True, day)


def offset_for_weekday(weekday: int, now: datetime) -> int:
    """Days from today to the next `weekday` (0 = Monday). Today counts as 0."""
    today = now.astimezone(IST).date()
    return (weekday - today.weekday()) % 7
