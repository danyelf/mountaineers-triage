"""Tests for mountaineers/calendar_io.py — mocked at the googleapiclient boundary."""
from datetime import date, datetime, time, timezone
from unittest.mock import MagicMock

import pytest

from mountaineers.scheduling import EventSpec, PT


@pytest.fixture(autouse=True)
def reset_service_cache():
    """Clear the lru_cache on build_calendar_service between tests."""
    from mountaineers import calendar_io
    calendar_io.build_calendar_service.cache_clear()
    yield
    calendar_io.build_calendar_service.cache_clear()


def test_list_events_in_range_parses_timed_and_all_day(monkeypatch):
    from mountaineers import calendar_io
    fake_service = MagicMock()
    primary_response = {
        "items": [
            {
                "id": "1",
                "summary": "AT&T training",
                "start": {"dateTime": "2026-05-30T09:00:00-07:00"},
                "end":   {"dateTime": "2026-05-30T17:00:00-07:00"},
                "transparency": "opaque",
            },
            {
                "id": "2",
                "summary": "Hold for SEAF?",
                "start": {"date": "2026-05-30"},
                "end":   {"date": "2026-05-31"},
                "transparency": "transparent",
            },
            {
                "id": "3",
                "summary": "recce block",
                "start": {"dateTime": "2026-05-30T19:00:00-07:00"},
                "end":   {"dateTime": "2026-05-30T20:00:00-07:00"},
                "recurringEventId": "abc",
            },
        ]
    }
    outdoorsy_response = {
        "items": [
            {
                "id": "4",
                "summary": "Hike with friends",
                "start": {"dateTime": "2026-05-30T08:00:00-07:00"},
                "end":   {"dateTime": "2026-05-30T12:00:00-07:00"},
            },
        ]
    }
    # side_effect length asserts list_events_in_range queries both calendars exactly once.
    fake_service.events().list().execute.side_effect = [primary_response, outdoorsy_response]
    monkeypatch.setattr(calendar_io, "build_calendar_service", lambda: fake_service)

    events = calendar_io.list_events_in_range(date(2026, 5, 30), date(2026, 5, 30))
    assert [e.id for e in events] == ["1", "2", "3", "4"]
    assert events[0].summary == "AT&T training"
    assert events[0].is_all_day is False
    assert events[1].is_all_day is True
    assert events[1].transparency == "transparent"
    assert events[2].recurring is True
    assert events[0].recurring is False
    assert events[3].summary == "Hike with friends"


def test_events_overlapping_filters_by_trip_dates():
    from mountaineers.calendar_io import CalendarEvent, events_overlapping
    on_target = CalendarEvent(
        id="a", summary="A",
        start=datetime(2026, 5, 30, 9, 0, tzinfo=PT),
        end=datetime(2026, 5, 30, 10, 0, tzinfo=PT),
        is_all_day=False, transparency="opaque", recurring=False,
    )
    next_day = CalendarEvent(
        id="b", summary="B",
        start=datetime(2026, 5, 31, 9, 0, tzinfo=PT),
        end=datetime(2026, 5, 31, 10, 0, tzinfo=PT),
        is_all_day=False, transparency="opaque", recurring=False,
    )
    selected = events_overlapping([on_target, next_day], date(2026, 5, 30), date(2026, 5, 30))
    assert [e.id for e in selected] == ["a"]


def test_find_existing_event_id_matches_exact_summary(monkeypatch):
    from mountaineers import calendar_io
    fake_service = MagicMock()
    fake_service.events().list().execute.return_value = {
        "items": [
            {"id": "wrong", "summary": "🏔️ Mountaineers — Other Trip (trip day)"},
            {"id": "right", "summary": "🏔️ Mountaineers — Eldorado (trip day)"},
        ]
    }
    monkeypatch.setattr(calendar_io, "build_calendar_service", lambda: fake_service)

    found = calendar_io.find_existing_event_id(
        on_date=date(2026, 5, 30),
        summary_exact="🏔️ Mountaineers — Eldorado (trip day)",
    )
    assert found == "right"


def test_find_existing_event_id_returns_none_when_no_match(monkeypatch):
    from mountaineers import calendar_io
    fake_service = MagicMock()
    fake_service.events().list().execute.return_value = {"items": []}
    monkeypatch.setattr(calendar_io, "build_calendar_service", lambda: fake_service)

    found = calendar_io.find_existing_event_id(
        on_date=date(2026, 5, 30),
        summary_exact="🏔️ Mountaineers — Eldorado (trip day)",
    )
    assert found is None


def test_insert_event_timed_posts_correct_body(monkeypatch):
    from mountaineers import calendar_io
    fake_service = MagicMock()
    fake_service.events().insert().execute.return_value = {"id": "new-id"}
    monkeypatch.setattr(calendar_io, "build_calendar_service", lambda: fake_service)

    spec = EventSpec(
        kind="registration-reminder",
        title="🏔️ Mountaineers — X (registration opens)",
        description="https://example.invalid/x",
        status="confirmed",
        transparency="opaque",
        all_day=False,
        start=datetime(2026, 5, 25, 9, 0, tzinfo=PT),
        end=datetime(2026, 5, 25, 9, 30, tzinfo=PT),
    )
    new_id = calendar_io.insert_event(spec)
    assert new_id == "new-id"
    insert_call = fake_service.events().insert.call_args
    body = insert_call.kwargs["body"]
    assert body["start"]["dateTime"] == "2026-05-25T09:00:00-07:00"
    assert body["end"]["dateTime"] == "2026-05-25T09:30:00-07:00"
    assert body["status"] == "confirmed"


def test_insert_event_all_day_posts_correct_body(monkeypatch):
    from mountaineers import calendar_io
    fake_service = MagicMock()
    fake_service.events().insert().execute.return_value = {"id": "all-day-id"}
    monkeypatch.setattr(calendar_io, "build_calendar_service", lambda: fake_service)

    spec = EventSpec(
        kind="trip-tag",
        title="🏔️ Mountaineers — Y (trip)",
        description="https://example.invalid/y",
        status="tentative",
        transparency="transparent",
        all_day=True,
        start_date=date(2026, 7, 26),
        end_date_exclusive=date(2026, 7, 29),
    )
    new_id = calendar_io.insert_event(spec)
    assert new_id == "all-day-id"
    body = fake_service.events().insert.call_args.kwargs["body"]
    assert body["start"]["date"] == "2026-07-26"
    assert body["end"]["date"] == "2026-07-29"
    assert body["transparency"] == "transparent"
