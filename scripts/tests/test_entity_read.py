from datetime import date

from mountaineers.entity import TripBlock, parse_entity_trips


SAMPLE_BODY = """\
preamble

## Trips

### 2026-05-02 — Thornton Lakes & Trappers Peak

- **Destination:** Thornton Lakes & Trappers Peak
- **Trip type:** Winter Scramble
- **Trip date:** Sat, May 2, 2026
- **Event URL:** https://www.mountaineers.org/activities/activities/winter-scramble-thornton-lakes-trappers-peak
- **Registration opens (non-priority):** Mon, Apr 27, 2026 at 12:00 PM
- **Decision:** pursue
- **Reminder target:** 2026-04-27
- **Parse:** OK

### 2026-06-13 — Longs Pass

- **Destination:** Longs Pass
- **Trip date:** Sat, Jun 13, 2026 — Sun, Jun 14, 2026
- **Event URL:** https://www.mountaineers.org/activities/activities/basic-backpack-longs-pass
- **Decision:** skip — conflict: SEAF
- **Parse:** OK

trailer
"""


def test_parse_entity_trips_extracts_two():
    trips = parse_entity_trips(SAMPLE_BODY)
    assert len(trips) == 2
    pursue, skip = trips
    assert isinstance(pursue, TripBlock)
    assert pursue.heading == "### 2026-05-02 — Thornton Lakes & Trappers Peak"
    assert pursue.destination == "Thornton Lakes & Trappers Peak"
    assert pursue.trip_date_start == date(2026, 5, 2)
    assert pursue.trip_date_end == date(2026, 5, 2)
    assert pursue.event_url == "https://www.mountaineers.org/activities/activities/winter-scramble-thornton-lakes-trappers-peak"
    assert pursue.decision == "pursue"
    assert pursue.reminder_target == date(2026, 4, 27)
    assert pursue.registration_open_non_priority == "Mon, Apr 27, 2026 at 12:00 PM"
    assert skip.decision.startswith("skip")
    assert skip.trip_date_start == date(2026, 6, 13)
    assert skip.trip_date_end == date(2026, 6, 14)


SAMPLE_PARTIAL = """\
preamble

## Trips

### 2026-05-02 — Trip A

- **Destination:** Trip A
- **Trip date:** Sat, May 2, 2026
- **Event URL:** https://example.invalid/a
- **Decision:** pursue — user pursue
- **Parse:** OK

### 2026-05-09 — Trip B (untriaged)

- **Destination:** Trip B
- **Trip date:** Sat, May 9, 2026
- **Event URL:** https://example.invalid/b
- **Parse:** OK

trailer
"""


def test_parse_entity_trips_sets_is_triaged_per_block():
    trips = parse_entity_trips(SAMPLE_PARTIAL)
    assert len(trips) == 2
    assert trips[0].is_triaged is True
    assert trips[1].is_triaged is False


def test_parse_entity_trips_sets_decision_kind():
    trips = parse_entity_trips(SAMPLE_PARTIAL)
    assert trips[0].decision_kind == "pursue"
    assert trips[1].decision_kind is None


def test_decision_kind_normalizes_skip_with_reason():
    body = """\
## Trips

### 2026-05-02 — X

- **Destination:** X
- **Decision:** skip — conflict: SEAF
- **Parse:** OK
"""
    trips = parse_entity_trips(body)
    assert trips[0].decision_kind == "skip"
