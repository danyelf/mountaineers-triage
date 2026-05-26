from datetime import date

from mountaineers.entity import render_trip_subsection
from mountaineers.event_parser import ParsedTrip


def make_full_trip() -> ParsedTrip:
    return ParsedTrip(
        event_url="https://www.mountaineers.org/activities/activities/winter-scramble-thornton-lakes-trappers-peak",
        destination="Thornton Lakes & Trappers Peak",
        trip_type="Winter Scramble",
        trip_date_start=date(2026, 5, 2),
        trip_date_end=date(2026, 5, 2),
        trip_date_raw="Sat, May 2, 2026",
        leader="Susan Shih",
        activity_type="Scrambling",
        committee="Seattle Alpine Scrambling Subcommittee - Winter Scrambling",
        audience="Adults, All Who Qualify",
        mileage="11.4 mi",
        elevation_gain="4,115 ft",
        difficulty="Very Strenuous",
        available_spots=2,
        total_capacity=4,
        assistant_leader_availability="FULL ( 2 capacity)",
        status="OPEN — 2/4 registered",
        registration_open_priority=None,
        registration_open_non_priority="Mon, Apr 27, 2026 at 12:00 PM",
        registration_closed="Thu, Apr 30, 2026 at 5:00 PM",
        permission_required=False,
        prerequisites=["Basic Alpine Climbing Course", "Alpine Scrambling Course"],
        # Parser output uses \n between paragraphs (BeautifulSoup walks <p>
        # siblings); the renderer trims to the first line.
        leaders_notes="I love this peak\nWe will need to leave early for the 2-2.5 hour drive.",
    )


def test_render_full_trip_has_required_lines():
    md = render_trip_subsection(make_full_trip())
    assert md.startswith("### 2026-05-02 — Thornton Lakes & Trappers Peak\n")
    assert "- **Destination:** Thornton Lakes & Trappers Peak" in md
    assert "- **Trip type:** Winter Scramble" in md
    assert "- **Trip date:** Sat, May 2, 2026" in md
    assert "- **Leader:** Susan Shih" in md
    assert "- **Event URL:** https://www.mountaineers.org/activities/activities/winter-scramble-thornton-lakes-trappers-peak" in md
    assert "- **Registration opens (non-priority):** Mon, Apr 27, 2026 at 12:00 PM" in md
    assert "- **Registration closes:** Thu, Apr 30, 2026 at 5:00 PM" in md
    assert "- **Status:** OPEN — 2/4 registered" in md
    assert "- **Mileage:** 11.4 mi" in md
    assert "- **Elevation gain:** 4,115 ft" in md
    assert "- **Difficulty:** Very Strenuous" in md
    assert "- **Permission required:** No" in md
    assert "- **Prerequisites:** Basic Alpine Climbing Course OR Alpine Scrambling Course" in md
    assert "**Leader's notes:**" in md
    assert "**Parse:** OK" in md
    # Low-value fields removed
    assert "Activity type" not in md
    assert "Committee" not in md
    assert "Audience" not in md
    assert "Assistant leader availability" not in md
    # Leader's notes truncated to first paragraph
    assert "I love this peak" in md
    assert "We will need to leave early" not in md


def test_render_trip_with_missing_fields_marks_incomplete():
    trip = make_full_trip()
    trip.leaders_notes = None
    trip.mileage = None
    trip.missing_fields = ["mileage", "leaders_notes"]
    md = render_trip_subsection(trip)
    assert "**Parse:** INCOMPLETE — missing: mileage, leaders_notes" in md


from mountaineers.entity import write_calendar_events_line


SAMPLE_BODY = """\
some preamble

## Trips

### 2026-05-02 — Thornton Lakes & Trappers Peak

- **Destination:** Thornton Lakes & Trappers Peak
- **Decision:** pursue
- **Reminder target:** 2026-04-27
- **Parse:** OK

### 2026-06-13 — Longs Pass

- **Destination:** Longs Pass
- **Decision:** skip
- **Parse:** OK

trailer text
"""


def test_writeback_appends_calendar_events_line():
    updated = write_calendar_events_line(
        SAMPLE_BODY,
        heading="### 2026-05-02 — Thornton Lakes & Trappers Peak",
        line="**Calendar events:**\n  - trip-date tag: `abc123` — 2026-05-02 07:00 PT\n  - registration reminder: `def456` — 2026-04-27 12:00 PT",
    )
    # New line lives after **Parse:** within the matching subsection.
    assert "trip-date tag: `abc123`" in updated
    # Other subsection untouched.
    assert "Longs Pass" in updated
    assert updated.count("trip-date tag") == 1


def test_writeback_skipped_decision_writes_none_line():
    updated = write_calendar_events_line(
        SAMPLE_BODY,
        heading="### 2026-06-13 — Longs Pass",
        line="**Calendar events:** none (skipped — decision=skip)",
    )
    assert "none (skipped — decision=skip)" in updated
    # Original first subsection still unaffected.
    assert "abc123" not in updated
