"""Google Calendar API I/O — both read and write paths.

The only place in the codebase that imports googleapiclient. Pure helpers
that consume the read-path dataclass (events_overlapping) live here too.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from functools import lru_cache

from googleapiclient.discovery import build

from mountaineers.auth import load_credentials
from mountaineers.config import load_config
from mountaineers.scheduling import EventSpec, PT


PRIMARY_CALENDAR_ID = "primary"


@dataclass(frozen=True)
class CalendarEvent:
    id: str
    summary: str
    start: datetime
    end: datetime
    is_all_day: bool
    transparency: str   # "opaque" | "transparent"
    recurring: bool


@lru_cache(maxsize=1)
def build_calendar_service():
    """Cached service factory. Tests bypass the cache by monkeypatching this name."""
    creds = load_credentials()
    return build("calendar", "v3", credentials=creds, cache_discovery=False)


def list_events_in_range(start: date, end: date) -> list[CalendarEvent]:
    """Return all events overlapping [start, end] in PT, across the primary
    calendar plus any secondary calendars configured in config.toml.

    The half-open window passed to Google is [start 00:00 PT, end+1 00:00 PT).
    """
    svc = build_calendar_service()
    time_min = datetime.combine(start, time.min, tzinfo=PT).isoformat()
    time_max = datetime.combine(end + timedelta(days=1), time.min, tzinfo=PT).isoformat()
    out: list[CalendarEvent] = []
    cfg = load_config()
    for cal_id in (PRIMARY_CALENDAR_ID, *cfg.secondary_read_calendars):
        items = (
            svc.events()
            .list(
                calendarId=cal_id,
                timeMin=time_min,
                timeMax=time_max,
                singleEvents=True,
                orderBy="startTime",
            )
            .execute()
            .get("items", [])
        )
        out.extend(_to_calendar_event(item) for item in items)
    return out


def _to_calendar_event(item: dict) -> CalendarEvent:
    start_raw = item["start"]
    end_raw = item["end"]
    is_all_day = "date" in start_raw
    if is_all_day:
        start_dt = datetime.fromisoformat(start_raw["date"]).replace(tzinfo=PT)
        end_dt = datetime.fromisoformat(end_raw["date"]).replace(tzinfo=PT)
    else:
        start_dt = datetime.fromisoformat(start_raw["dateTime"])
        end_dt = datetime.fromisoformat(end_raw["dateTime"])
    return CalendarEvent(
        id=item["id"],
        summary=item.get("summary", ""),
        start=start_dt,
        end=end_dt,
        is_all_day=is_all_day,
        transparency=item.get("transparency", "opaque"),
        recurring=bool(item.get("recurringEventId")),
    )


def events_overlapping(
    events: list[CalendarEvent], trip_start: date, trip_end: date
) -> list[CalendarEvent]:
    """Pure-Python filter — caller already has the events from a single batch call."""
    win_start = datetime.combine(trip_start, time.min, tzinfo=PT)
    win_end = datetime.combine(trip_end + timedelta(days=1), time.min, tzinfo=PT)
    return [e for e in events if e.end > win_start and e.start < win_end]


def find_existing_event_id(*, on_date: date, summary_exact: str) -> str | None:
    """Return the ID of an existing 🏔️ Mountaineers event on `on_date` whose
    summary exactly matches `summary_exact`, or None.
    """
    svc = build_calendar_service()
    start_dt = datetime.combine(on_date, time.min, tzinfo=PT)
    end_dt = datetime.combine(on_date, time.max, tzinfo=PT)
    resp = (
        svc.events()
        .list(
            calendarId=PRIMARY_CALENDAR_ID,
            timeMin=start_dt.isoformat(),
            timeMax=end_dt.isoformat(),
            q="🏔️",
            singleEvents=True,
        )
        .execute()
    )
    for item in resp.get("items", []):
        if item.get("summary", "") == summary_exact:
            return item.get("id")
    return None


def delete_event(event_id: str) -> bool:
    """Delete one event from PRIMARY_CALENDAR_ID. Returns True if deleted, False
    if it was already gone (404/410). Other HTTP errors propagate.
    """
    from googleapiclient.errors import HttpError

    svc = build_calendar_service()
    try:
        svc.events().delete(calendarId=PRIMARY_CALENDAR_ID, eventId=event_id).execute()
        return True
    except HttpError as exc:
        if exc.resp.status in (404, 410):
            return False
        raise


def insert_event(spec: EventSpec) -> str:
    """Create a single Google Calendar event from an EventSpec. Returns the new event ID."""
    svc = build_calendar_service()
    if spec.all_day:
        assert spec.start_date is not None and spec.end_date_exclusive is not None
        body = {
            "summary": spec.title,
            "description": spec.description,
            "status": spec.status,
            "transparency": spec.transparency,
            "start": {"date": spec.start_date.isoformat()},
            "end": {"date": spec.end_date_exclusive.isoformat()},
        }
    else:
        assert spec.start is not None and spec.end is not None
        tz_name = PT.key
        body = {
            "summary": spec.title,
            "description": spec.description,
            "status": spec.status,
            "transparency": spec.transparency,
            "start": {
                "dateTime": spec.start.isoformat(),
                "timeZone": tz_name,
            },
            "end": {
                "dateTime": spec.end.isoformat(),
                "timeZone": tz_name,
            },
        }
    resp = svc.events().insert(calendarId=PRIMARY_CALENDAR_ID, body=body).execute()
    return resp["id"]
