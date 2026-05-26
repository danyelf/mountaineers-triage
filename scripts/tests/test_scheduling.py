from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from mountaineers.entity import TripBlock
from mountaineers.scheduling import EventSpec, decide_events_for_trip

PT = ZoneInfo("America/Los_Angeles")


def make_block(**kw) -> TripBlock:
    defaults = dict(
        heading="### 2026-05-02 — Thornton",
        destination="Thornton Lakes & Trappers Peak",
        trip_date_start=date(2026, 5, 2),
        trip_date_end=date(2026, 5, 2),
        event_url="https://example.invalid/thornton",
        decision="pursue",
        reminder_target=date(2026, 4, 27),
        registration_open_priority=None,
        registration_open_non_priority="Mon, Apr 27, 2026 at 12:00 PM",
    )
    defaults.update(kw)
    return TripBlock(**defaults)


def test_single_day_pursue_creates_two_events():
    specs = decide_events_for_trip(make_block())
    assert len(specs) == 2
    tag, reminder = specs

    assert tag.kind == "trip-tag"
    assert tag.title == "🏔️ TRIP · Thornton Lakes & Trappers Peak"
    assert tag.description == "https://example.invalid/thornton"
    assert tag.status == "tentative"
    assert tag.transparency == "opaque"  # 30-min event, opaque is fine; doesn't span days
    assert tag.start == datetime(2026, 5, 2, 7, 0, tzinfo=PT)
    assert tag.end == datetime(2026, 5, 2, 7, 30, tzinfo=PT)
    assert tag.all_day is False

    assert reminder.kind == "registration-reminder"
    assert reminder.title == "🏔️ REG · Thornton Lakes & Trappers Peak"
    assert reminder.status == "confirmed"
    assert reminder.start == datetime(2026, 4, 27, 12, 0, tzinfo=PT)
    assert reminder.end == datetime(2026, 4, 27, 12, 30, tzinfo=PT)


def test_multi_day_creates_all_day_span():
    specs = decide_events_for_trip(make_block(
        trip_date_start=date(2026, 7, 26),
        trip_date_end=date(2026, 7, 28),
    ))
    tag = specs[0]
    assert tag.all_day is True
    assert tag.transparency == "transparent"
    assert tag.status == "tentative"
    # Google Calendar's end.date is exclusive — last day + 1.
    assert tag.start_date == date(2026, 7, 26)
    assert tag.end_date_exclusive == date(2026, 7, 29)


def test_skip_decision_yields_no_events():
    specs = decide_events_for_trip(make_block(decision="skip — conflict: SEAF"))
    assert specs == []


def test_wishlist_decision_yields_no_events():
    specs = decide_events_for_trip(make_block(decision="wishlist — user wishlist"))
    assert specs == []


def test_priority_reminder_uses_priority_time():
    specs = decide_events_for_trip(make_block(
        reminder_target=date(2026, 4, 27),
        registration_open_priority="Mon, Apr 27, 2026 at 12:00 PM",
        registration_open_non_priority="Wed, Jul 1, 2026",
    ))
    reminder = specs[1]
    assert reminder.start == datetime(2026, 4, 27, 12, 0, tzinfo=PT)


def test_no_open_time_falls_back_to_9am():
    specs = decide_events_for_trip(make_block(
        reminder_target=date(2026, 7, 1),
        registration_open_priority=None,
        registration_open_non_priority="Wed, Jul 1, 2026",
    ))
    reminder = specs[1]
    assert reminder.start == datetime(2026, 7, 1, 9, 0, tzinfo=PT)


import pytest
from mountaineers.scheduling import compute_reminder_target


def make_minimal_block(reg_priority=None, reg_non_priority=None):
    return TripBlock(
        heading="### 2026-05-30 — X",
        destination="X",
        trip_date_start=date(2026, 5, 30),
        trip_date_end=date(2026, 5, 30),
        event_url="https://example.invalid/x",
        decision=None,
        reminder_target=None,
        registration_open_priority=reg_priority,
        registration_open_non_priority=reg_non_priority,
    )


def test_only_priority_listed_uses_priority():
    block = make_minimal_block(
        reg_priority="Mon, May 4, 2026 at 5:00 PM",
        reg_non_priority=None,
    )
    assert compute_reminder_target(block) == date(2026, 5, 4)


def test_only_non_priority_listed_uses_non_priority():
    block = make_minimal_block(
        reg_priority=None,
        reg_non_priority="Mon, May 4, 2026 at 7:00 AM",
    )
    assert compute_reminder_target(block) == date(2026, 5, 4)


def test_both_listed_uses_non_priority():
    block = make_minimal_block(
        reg_priority="Mon, May 4, 2026 at 5:00 PM",
        reg_non_priority="Mon, May 25, 2026",
    )
    assert compute_reminder_target(block) == date(2026, 5, 25)


def test_neither_listed_returns_today_with_warning(monkeypatch, capsys):
    fixed_today = date(2026, 4, 29)
    monkeypatch.setattr("mountaineers.scheduling._today", lambda: fixed_today)
    block = make_minimal_block(reg_priority=None, reg_non_priority=None)
    target = compute_reminder_target(block)
    assert target == fixed_today
    err = capsys.readouterr().err
    assert "WARNING" in err
    assert block.destination in err
