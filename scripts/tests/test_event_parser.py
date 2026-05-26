"""Parser tests — each test parametrized over saved fixture pages."""
from __future__ import annotations

from pathlib import Path

import pytest

from mountaineers.event_parser import ParsedTrip, ParseError, parse_event_page

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "event_pages"
URLS = {
    "thornton.html":   "https://www.mountaineers.org/activities/activities/winter-scramble-thornton-lakes-trappers-peak",
    "slab-tower.html": "https://www.mountaineers.org/activities/activities/basic-rock-climb-slippery-slab-tower-northeast-face-38",
    "hawkins.html":    "https://www.mountaineers.org/activities/activities/alpine-scramble-hawkins-mountain-38",
    "rainier-dc.html": "https://www.mountaineers.org/activities/activities/basic-glacier-climb-mount-rainier-disappointment-cleaver-32",
    "longs-pass.html": "https://www.mountaineers.org/activities/activities/basic-backpack-longs-pass",
}


def parse(name: str) -> ParsedTrip:
    html = (FIXTURES_DIR / name).read_text()
    result = parse_event_page(html, URLS[name])
    assert isinstance(result, ParsedTrip), f"expected ParsedTrip, got {type(result).__name__}"
    return result


def test_parses_returns_dataclass():
    result = parse("thornton.html")
    assert result.event_url == URLS["thornton.html"]


TITLE_EXPECTATIONS = {
    "thornton.html":   ("Winter Scramble",     "Thornton Lakes & Trappers Peak"),
    "slab-tower.html": ("Basic Rock Climb",    "Slippery Slab Tower/Northeast Face"),
    "hawkins.html":    ("Alpine Scramble",     "Hawkins Mountain"),
    "rainier-dc.html": ("Basic Glacier Climb", "Mount Rainier/Disappointment Cleaver"),
    "longs-pass.html": ("Basic Backpack",      "Longs Pass"),
}


@pytest.mark.parametrize("fixture,expected", list(TITLE_EXPECTATIONS.items()))
def test_trip_type(fixture: str, expected: tuple[str, str]):
    expected_type, _ = expected
    assert parse(fixture).trip_type == expected_type


@pytest.mark.parametrize("fixture,expected", list(TITLE_EXPECTATIONS.items()))
def test_destination(fixture: str, expected: tuple[str, str]):
    _, expected_destination = expected
    assert parse(fixture).destination == expected_destination


from datetime import date

DATE_EXPECTATIONS = {
    "thornton.html":   (date(2026, 5, 2),  date(2026, 5, 2),  "Sat, May 2, 2026"),
    "slab-tower.html": (date(2026, 9, 19), date(2026, 9, 19), "Sat, Sep 19, 2026"),
    "hawkins.html":    (date(2026, 4, 27), date(2026, 4, 27), "Mon, Apr 27, 2026"),
    "rainier-dc.html": (date(2026, 7, 26), date(2026, 7, 28), "Sun, Jul 26, 2026 — Tue, Jul 28, 2026"),
    "longs-pass.html": (date(2026, 6, 13), date(2026, 6, 14), "Sat, Jun 13, 2026 — Sun, Jun 14, 2026"),
}

DETAILS_EXPECTATIONS = {
    "thornton.html":   ("Scrambling",   "Seattle Alpine Scrambling Subcommittee - Winter Scrambling", "Adults, All Who Qualify"),
    "slab-tower.html": ("Climbing",     "Olympia Basic Alpine Climbing",                              "Adults"),
    "hawkins.html":    ("Scrambling",   "Seattle Alpine Scrambling",                                  "All Who Qualify, Adults"),
    "rainier-dc.html": ("Climbing",     "Seattle Climbing Committee",                                 "Adults"),
    "longs-pass.html": ("Backpacking",  "Tacoma Hiking & Backpacking Committee",                      "All Who Qualify, Adults"),
}


@pytest.mark.parametrize("fixture,expected", list(DATE_EXPECTATIONS.items()))
def test_trip_dates(fixture: str, expected: tuple[date, date, str]):
    start, end, raw = expected
    p = parse(fixture)
    assert p.trip_date_start == start
    assert p.trip_date_end == end
    assert p.trip_date_raw == raw


@pytest.mark.parametrize("fixture,expected", list(DETAILS_EXPECTATIONS.items()))
def test_details_block(fixture: str, expected: tuple[str, str, str]):
    activity_type, committee, audience = expected
    p = parse(fixture)
    assert p.activity_type == activity_type
    assert p.committee == committee
    assert p.audience == audience


LEADER_EXPECTATIONS = {
    "thornton.html":   "Susan Shih",
    "slab-tower.html": "Siana Wong",
    "hawkins.html":    "Daryl Harrison",
    "rainier-dc.html": "Karl Themer",
    "longs-pass.html": "Brian Carpenter",
}


@pytest.mark.parametrize("fixture,expected", list(LEADER_EXPECTATIONS.items()))
def test_leader(fixture: str, expected: str):
    assert parse(fixture).leader == expected


STAT_EXPECTATIONS = {
    # (mileage, elevation_gain, difficulty)
    "thornton.html":   ("11.4 mi", "4,115 ft", "Very Strenuous"),
    "slab-tower.html": (None,      "4,200 ft", "Basic Rock Climb, Strenuous 2, Technical 2, Basic Experience Climb"),
    "hawkins.html":    ("8.0 mi",  "3,950 ft", "Technical 3, Strenuous 3"),
    "rainier-dc.html": ("15.0 mi", "8,790 ft", "Basic Glacier Climb, Strenuous 5, Technical 5, Basic Experience Climb"),
    "longs-pass.html": ("18.0 mi", "5,500 ft", "Strenuous"),
}


@pytest.mark.parametrize("fixture,expected", list(STAT_EXPECTATIONS.items()))
def test_stats(fixture: str, expected: tuple[str | None, str | None, str | None]):
    mileage, elevation, difficulty = expected
    p = parse(fixture)
    assert p.mileage == mileage
    assert p.elevation_gain == elevation
    assert p.difficulty == difficulty


AVAILABILITY_EXPECTATIONS = {
    # (available_spots, total_capacity, status, assistant_leader_availability)
    "thornton.html":   (2, 4, "OPEN — 2/4 registered", "FULL ( 2 capacity)"),
    "slab-tower.html": (2, 2, "OPEN — 0/2 registered", "FULL ( 2 capacity)"),
    "hawkins.html":    (7, 9, "OPEN — 2/9 registered", "FULL ( 3 capacity)"),
    "rainier-dc.html": (6, 8, "OPEN — 2/8 registered", "3 ( 4 capacity)"),
    "longs-pass.html": (4, 4, "OPEN — 0/4 registered", None),
}


@pytest.mark.parametrize("fixture,expected", list(AVAILABILITY_EXPECTATIONS.items()))
def test_availability(fixture: str, expected: tuple):
    avail, cap, status, asst = expected
    p = parse(fixture)
    assert p.available_spots == avail
    assert p.total_capacity == cap
    assert p.status == status
    assert p.assistant_leader_availability == asst


REGISTRATION_EXPECTATIONS = {
    # (priority, non_priority, closed)
    "thornton.html":   (None,                          "Mon, Apr 27, 2026 at 12:00 PM", "Thu, Apr 30, 2026 at 5:00 PM"),
    "slab-tower.html": ("Sun, Jul 19, 2026 at 12:00 AM", "Wed, Aug 19, 2026",           "Fri, Sep 11, 2026 at 5:00 PM"),
    "hawkins.html":    (None,                          "Fri, Apr 24, 2026 at 3:55 PM",  "Sun, Apr 26, 2026 at 12:00 PM"),
    "rainier-dc.html": ("Mon, Apr 27, 2026 at 12:00 PM", "Wed, Jul 1, 2026",            "Mon, Jul 6, 2026 at 5:00 PM"),
    "longs-pass.html": (None,                          "Sun, May 10, 2026 at 7:00 PM",  "Thu, Jun 11, 2026 at 5:00 PM"),
}


@pytest.mark.parametrize("fixture,expected", list(REGISTRATION_EXPECTATIONS.items()))
def test_registration_windows(fixture: str, expected: tuple):
    pri, non_pri, closed = expected
    p = parse(fixture)
    assert p.registration_open_priority == pri
    assert p.registration_open_non_priority == non_pri
    assert p.registration_closed == closed


PREREQ_EXPECTATIONS = {
    # (permission_required, prerequisites)
    "thornton.html":   (False, ["Basic Alpine Climbing Course", "Alpine Scrambling Course"]),
    "slab-tower.html": (True,  ["Basic Alpine Climbing Course Student", "Following Alpine Rock Course",
                                "Basic Alpine Climbing Course",         "Following Alpine Rock Course Student"]),
    "hawkins.html":    (False, []),
    "rainier-dc.html": (True,  ["Basic Glacier Travel Course", "Basic Alpine Climbing Course Student",
                                "Basic Alpine Climbing Course", "Basic Glacier Travel Course Student"]),
    "longs-pass.html": (True,  ["Backpacking Course", "Backpacking Course Student"]),
}


@pytest.mark.parametrize("fixture,expected", list(PREREQ_EXPECTATIONS.items()))
def test_permission_and_prereqs(fixture: str, expected: tuple):
    perm, prereqs = expected
    p = parse(fixture)
    assert p.permission_required == perm
    assert p.prerequisites == prereqs


LEADER_NOTES_PRESENCE = {
    "thornton.html":   "I love this peak",
    "slab-tower.html": "Please wait until registration opens",
    "hawkins.html":    "If we cannot park at the trailhead",
    "rainier-dc.html": "reservation fee paid back to leader",
    "longs-pass.html": "DeRoux trailhead",
}


@pytest.mark.parametrize("fixture,marker", list(LEADER_NOTES_PRESENCE.items()))
def test_leaders_notes_contains(fixture: str, marker: str):
    p = parse(fixture)
    assert p.leaders_notes is not None
    assert marker in p.leaders_notes


def test_parse_error_on_no_h1():
    result = parse_event_page("<html><body>nope</body></html>", "https://example.invalid/")
    assert isinstance(result, ParseError)
    assert "h1" in result.reason.lower()


def test_thornton_has_no_missing_fields():
    p = parse("thornton.html")
    # The thornton fixture provides every field — list any missing for diagnosis.
    assert p.missing_fields == [], f"thornton missing_fields = {p.missing_fields}"
