"""Pure-function event-decision logic for triage.py.

Given a TripBlock with a user-approved decision, return the list of
EventSpec records to create. Also exposes compute_reminder_target for the
date-picking rule. No I/O.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from mountaineers.config import load_config
from mountaineers.entity import TripBlock

PT = load_config().local_tz
# Title prefixes are short and lead with the discriminator so a packed calendar
# view shows trip-vs-registration before the destination name gets truncated.
TRIP_TITLE_PREFIX = "🏔️ TRIP · "
REG_TITLE_PREFIX = "🏔️ REG · "
FALLBACK_OPEN_HOUR = 9  # PT, when only a date is listed


@dataclass
class EventSpec:
    """A single Google Calendar event to create."""
    kind: str  # "trip-tag" | "registration-reminder"
    title: str
    description: str
    status: str            # "tentative" | "confirmed"
    transparency: str      # "transparent" | "opaque"
    all_day: bool
    # For timed events:
    start: datetime | None = None
    end: datetime | None = None
    # For all-day events (multi-day spans):
    start_date: date | None = None
    end_date_exclusive: date | None = None  # Google semantics


_DT_RE = re.compile(
    r"(?P<dow>\w{3}),\s+(?P<month>\w{3})\s+(?P<day>\d{1,2}),\s+(?P<year>\d{4})"
    r"(?:\s+at\s+(?P<hour>\d{1,2}):(?P<minute>\d{2})\s+(?P<ampm>AM|PM))?",
    re.IGNORECASE,
)


def _parse_registration_string(s: str) -> tuple[date, time | None] | None:
    """Parse strings like 'Mon, Apr 27, 2026 at 12:00 PM' into (date, optional time)."""
    if not s:
        return None
    m = _DT_RE.search(s)
    if not m:
        return None
    d = datetime.strptime(f"{m['month']} {m['day']} {m['year']}", "%b %d %Y").date()
    if m["hour"]:
        h = int(m["hour"]) % 12
        if m["ampm"].upper() == "PM":
            h += 12
        return d, time(h, int(m["minute"]))
    return d, None


def decide_events_for_trip(block: TripBlock) -> list[EventSpec]:
    """Return the EventSpec list for a trip's decision.

    Every `pursue` decision yields exactly two events — a trip-day tag and a
    registration reminder. Returns [] when the decision isn't pursue or when
    required fields are missing. The caller surfaces missing-required-fields
    errors separately.
    """
    if not block.decision:
        return []
    decision = block.decision.split("—")[0].strip().lower()  # decisions can include reasons
    decision_kind = decision.split()[0] if decision else ""
    if decision_kind != "pursue":
        return []
    if block.destination is None or block.event_url is None:
        return []
    if block.trip_date_start is None or block.trip_date_end is None:
        return []
    if block.reminder_target is None:
        return []

    # Trip-day tag — single-day vs multi-day shape.
    if block.trip_date_start == block.trip_date_end:
        start = datetime.combine(block.trip_date_start, datetime.min.time(), tzinfo=PT).replace(hour=7, minute=0)
        end = start.replace(minute=30)
        tag = EventSpec(
            kind="trip-tag",
            title=f"{TRIP_TITLE_PREFIX}{block.destination}",
            description=block.event_url,
            status="tentative",
            transparency="opaque",
            all_day=False,
            start=start,
            end=end,
        )
    else:
        tag = EventSpec(
            kind="trip-tag",
            title=f"{TRIP_TITLE_PREFIX}{block.destination}",
            description=block.event_url,
            status="tentative",
            transparency="transparent",
            all_day=True,
            start_date=block.trip_date_start,
            end_date_exclusive=block.trip_date_end + timedelta(days=1),
        )

    # Registration reminder — pick the matching registration field.
    pri = _parse_registration_string(block.registration_open_priority or "")
    non_pri = _parse_registration_string(block.registration_open_non_priority or "")
    matching: tuple[date, time | None] | None = None
    if pri and pri[0] == block.reminder_target:
        matching = pri
    elif non_pri and non_pri[0] == block.reminder_target:
        matching = non_pri

    if matching and matching[1] is not None:
        t = matching[1]
    else:
        t = time(FALLBACK_OPEN_HOUR, 0)
    rem_start = datetime.combine(block.reminder_target, t, tzinfo=PT)
    rem_end = rem_start + timedelta(minutes=30)

    reminder = EventSpec(
        kind="registration-reminder",
        title=f"{REG_TITLE_PREFIX}{block.destination}",
        description=block.event_url,
        status="confirmed",
        transparency="opaque",
        all_day=False,
        start=rem_start,
        end=rem_end,
    )

    return [tag, reminder]


def _today() -> date:
    """Indirection seam so tests can monkeypatch the date for the neither-listed case."""
    return date.today()


def _maybe_parse_open_date(s: str | None) -> date | None:
    if not s:
        return None
    if s.strip().lower() == "not listed":
        return None
    parsed = _parse_registration_string(s)
    if parsed is None:
        return None
    return parsed[0]


def compute_reminder_target(block: TripBlock) -> date:
    """Pick the reminder date from a TripBlock's registration fields.

    Rule:
    - Only one of priority / non-priority parses → that one
    - Both parse → non-priority (user rule: presumed not in any priority cohort)
    - Neither parses → today (with stderr warning)
    """
    pri = _maybe_parse_open_date(block.registration_open_priority)
    non = _maybe_parse_open_date(block.registration_open_non_priority)
    if non is not None:
        return non
    if pri is not None:
        return pri
    today = _today()
    print(
        f"WARNING: no parseable registration date for trip {block.destination!r}; "
        f"defaulting reminder_target to {today.isoformat()}",
        file=sys.stderr,
    )
    return today
