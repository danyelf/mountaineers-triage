"""Parse a Mountaineers event page into a ParsedTrip dataclass.

Pure function over HTML strings — no HTTP, no I/O. The selector dictionary
at the top of the module is the only place to update if mountaineers.org's
DOM shifts.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime


@dataclass
class ParsedTrip:
    """Fields extracted from one Mountaineers activity page."""

    event_url: str

    # Title block
    destination: str | None = None
    trip_type: str | None = None

    # Date block (.details)
    trip_date_start: date | None = None
    trip_date_end: date | None = None
    trip_date_raw: str | None = None
    activity_type: str | None = None
    committee: str | None = None
    audience: str | None = None
    leader: str | None = None

    # Stat block
    mileage: str | None = None
    elevation_gain: str | None = None
    difficulty: str | None = None

    # Availability block
    available_spots: int | None = None
    total_capacity: int | None = None
    assistant_leader_availability: str | None = None
    status: str | None = None  # derived: "OPEN — N/M registered" | "FULL"

    # Registration windows
    registration_open_priority: str | None = None
    registration_open_non_priority: str | None = None
    registration_closed: str | None = None

    # Prereqs / permission
    permission_required: bool = False
    prerequisites: list[str] = field(default_factory=list)

    # Narrative
    leaders_notes: str | None = None

    # Tracking
    missing_fields: list[str] = field(default_factory=list)


@dataclass
class ParseError:
    """Hard failure — the page didn't look like an event page at all."""
    reason: str


# "Sat, May 2, 2026" or "Sun, Jul 26, 2026 — Tue, Jul 28, 2026"
# The em-dash is what mountaineers.org actually emits between range halves.
_DATE_PART_RE = re.compile(
    r"(?P<dow>Mon|Tue|Wed|Thu|Fri|Sat|Sun),\s+"
    r"(?P<month>Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+"
    r"(?P<day>\d{1,2}),\s+(?P<year>\d{4})"
)


def _parse_one_date(s: str) -> date | None:
    m = _DATE_PART_RE.search(s)
    if not m:
        return None
    return datetime.strptime(
        f"{m['month']} {m['day']} {m['year']}", "%b %d %Y"
    ).date()


def _parse_details_block(parsed: ParsedTrip, soup) -> None:
    details = soup.select_one(".details")
    if details is None:
        parsed.missing_fields.extend([
            "trip_date_start", "trip_date_end", "trip_date_raw",
            "activity_type", "committee", "audience",
        ])
        return

    text = details.get_text("\n", strip=True)
    lines = [ln for ln in (l.strip() for l in text.split("\n")) if ln]

    # First non-empty line(s) make up the date string. A multi-day range
    # arrives as two lines, the second beginning with "—".
    if not lines:
        parsed.missing_fields.append("trip_date_raw")
    else:
        date_lines: list[str] = [lines[0]]
        if len(lines) > 1 and lines[1].startswith("—"):
            date_lines.append(lines[1])
        raw = " ".join(date_lines)
        parsed.trip_date_raw = raw
        if "—" in raw:
            left, _, right = raw.partition("—")
            parsed.trip_date_start = _parse_one_date(left)
            parsed.trip_date_end = _parse_one_date(right)
        else:
            d = _parse_one_date(raw)
            parsed.trip_date_start = d
            parsed.trip_date_end = d
        for fname in ("trip_date_start", "trip_date_end"):
            if getattr(parsed, fname) is None:
                parsed.missing_fields.append(fname)

    # The rest of the block is "Label : Value" pairs — Plone wraps these as
    # adjacent strings inside the same wrapper. Walk pairs.
    # Labels may appear as "Activity Type:" (colon attached) or as
    # "Committee" followed by ":" on the next line.
    label_to_attr = {
        "Activity Type": "activity_type",
        "Committee": "committee",
        "Audience": "audience",
    }
    seen: set[str] = set()
    for i, ln in enumerate(lines):
        # Strip trailing colon to normalise both "Activity Type:" and "Committee"
        cleaned = ln.rstrip(":").strip()
        if cleaned in label_to_attr and i + 1 < len(lines):
            value = lines[i + 1].strip()
            # Skip a bare ":" separator that Plone emits for some labels
            if value == ":":
                value = lines[i + 2].strip() if i + 2 < len(lines) else ""
            setattr(parsed, label_to_attr[cleaned], value or None)
            seen.add(cleaned)
    for label, attr in label_to_attr.items():
        if label not in seen:
            parsed.missing_fields.append(attr)


def _parse_leader(parsed: ParsedTrip, soup) -> None:
    # The element with a class containing "leader" wraps "Contacts {Name} Primary Leader".
    for el in soup.select("[class*=leader]"):
        text = el.get_text(" ", strip=True)
        if "Primary Leader" in text:
            # Trim "Contacts " prefix and " Primary Leader" suffix; collapse whitespace.
            inner = text
            if inner.lower().startswith("contacts "):
                inner = inner[len("Contacts "):]
            inner = inner.replace("Primary Leader", "").strip()
            inner = re.sub(r"\s+", " ", inner)
            if inner:
                parsed.leader = inner
                return
    parsed.missing_fields.append("leader")


def parse_event_page(html: str, url: str) -> ParsedTrip | ParseError:
    """Parse a saved Mountaineers event-page HTML into a ParsedTrip.

    Returns ParseError only on hard structural failures (no <h1>, no .details
    block). Otherwise returns ParsedTrip with as many fields populated as the
    page provides; missing fields are listed in `missing_fields` so callers
    can surface a `**Parse:** INCOMPLETE — missing: …` line.
    """
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    h1 = soup.find("h1")
    if h1 is None:
        return ParseError(reason="no <h1> on page — not a Mountaineers activity page?")

    parsed = ParsedTrip(event_url=url)
    _parse_title(parsed, h1.get_text(" ", strip=True))
    _parse_details_block(parsed, soup)
    _parse_leader(parsed, soup)
    _parse_stats(parsed, soup)
    _parse_availability(parsed, soup)
    _parse_registration(parsed, soup)
    _parse_permission_and_prereqs(parsed, soup)
    _parse_leaders_notes(parsed, soup)
    return parsed


def _parse_strong_label_li(soup, label: str) -> str | None:
    """Find <li><strong>{label}:</strong><span>{value}</span></li>."""
    for strong in soup.find_all("strong"):
        if strong.get_text(strip=True).rstrip(":").strip() == label:
            li = strong.find_parent("li")
            if li is None:
                continue
            span = strong.find_next("span")
            if span:
                return span.get_text(strip=True)
    return None


def _parse_stats(parsed: ParsedTrip, soup) -> None:
    parsed.mileage = _parse_strong_label_li(soup, "Mileage")
    if parsed.mileage is None:
        parsed.missing_fields.append("mileage")
    parsed.elevation_gain = _parse_strong_label_li(soup, "Elevation Gain")
    if parsed.elevation_gain is None:
        parsed.missing_fields.append("elevation_gain")

    diff_el = soup.select_one(".DifficultyScore")
    if diff_el is not None:
        text = diff_el.get_text(" ", strip=True)
        # Strip "Difficulty:" prefix that the <label> contributes.
        text = re.sub(r"^Difficulty:\s*", "", text)
        parsed.difficulty = text or None
    if parsed.difficulty is None:
        parsed.missing_fields.append("difficulty")


def _parse_title(parsed: ParsedTrip, h1_text: str) -> None:
    # Format: "{Type} - {Name}" — split on the first " - ".
    if " - " in h1_text:
        trip_type, _, destination = h1_text.partition(" - ")
        parsed.trip_type = trip_type.strip()
        parsed.destination = destination.strip()
    else:
        parsed.missing_fields.extend(["trip_type", "destination"])


_AVAIL_RE = re.compile(r"^(?P<spots>FULL|\d+)\s*\(\s*(?P<cap>\d+)\s*capacity\s*\)\s*$", re.IGNORECASE)


def _li_after_label(soup, label_text: str) -> str | None:
    """Return the cleaned text of the <li> wrapping <label>{label_text}:</label>."""
    for lab in soup.find_all("label"):
        if lab.get_text(strip=True).rstrip(":").strip() == label_text:
            li = lab.find_parent("li")
            if li:
                # Strip the label itself, keep the rest.
                lab.extract()
                text = li.get_text(" ", strip=True)
                # Collapse whitespace and trim.
                return re.sub(r"\s+", " ", text).strip()
    return None


def _parse_registration(parsed: ParsedTrip, soup) -> None:
    pri = _li_after_label(soup, "Priority Registration Open")
    non_pri = _li_after_label(soup, "Non-Priority Registration Open")
    plain = _li_after_label(soup, "Registration Open")  # only when no priority
    closed = _li_after_label(soup, "Registration Closed")

    if pri:
        # Explicit "Priority Registration Open:" label present.
        parsed.registration_open_priority = pri
        parsed.registration_open_non_priority = non_pri
    elif non_pri:
        # "Registration Open:" + "Non-Priority Registration Open:" pattern:
        # the earlier "Registration Open:" is semantically the priority window.
        parsed.registration_open_priority = plain
        parsed.registration_open_non_priority = non_pri
    else:
        # No priority window — plain "Registration Open:" is the non-priority window.
        parsed.registration_open_priority = None
        parsed.registration_open_non_priority = plain

    parsed.registration_closed = closed

    if parsed.registration_open_non_priority is None:
        parsed.missing_fields.append("registration_open_non_priority")
    if parsed.registration_closed is None:
        parsed.missing_fields.append("registration_closed")
    # registration_open_priority is genuinely optional — don't flag it as missing
    # when the page simply lacks a priority window. The user's reminder logic
    # only consults it when the value is non-null.


def _parse_leaders_notes(parsed: ParsedTrip, soup) -> None:
    # The label is a <label>Leader's notes</label> inside a <div> within
    # .content-text.  The notes are the sibling paragraph elements in the
    # same wrapping <div>.  We scope the regex to the str() of that <div>
    # so we never accidentally match the meta-description at the top of the page.
    for label in soup.find_all("label"):
        if re.match(r"^\s*Leader'?s notes\s*$", label.get_text(), re.IGNORECASE):
            container = label.parent  # the <div> that wraps label + <p> tags
            if container is None:
                continue
            raw = str(container)
            m = re.search(
                r"Leader'?s notes(.*?)(?:Meeting place and time|Route/Place|Recommended Maps|$)",
                raw, re.DOTALL | re.IGNORECASE,
            )
            if m:
                from bs4 import BeautifulSoup
                text = BeautifulSoup(m.group(1), "html.parser").get_text("\n", strip=True)
                text = re.sub(r"\n{3,}", "\n\n", text).strip()
                parsed.leaders_notes = text or None
                if parsed.leaders_notes is None:
                    parsed.missing_fields.append("leaders_notes")
                return
    parsed.missing_fields.append("leaders_notes")


def _parse_permission_and_prereqs(parsed: ParsedTrip, soup) -> None:
    parsed.permission_required = any(
        lab.get_text(strip=True).rstrip(":").strip() == "Leadership Permission Required"
        for lab in soup.find_all("label")
    )

    prereq_block = soup.select_one(".prereqs")
    if prereq_block is None:
        # Genuinely optional — many trips have no prerequisites.
        parsed.prerequisites = []
        return
    items: list[str] = []
    for li in prereq_block.find_all("li"):
        text = li.get_text(" ", strip=True)
        text = re.sub(r"\s+", " ", text).strip()
        if text:
            items.append(text)
    parsed.prerequisites = items


def _parse_availability(parsed: ParsedTrip, soup) -> None:
    main = _li_after_label(soup, "Availability")
    if main is None:
        parsed.missing_fields.extend([
            "available_spots", "total_capacity", "status",
        ])
    else:
        m = _AVAIL_RE.match(main)
        if m:
            spots_str = m["spots"]
            cap = int(m["cap"])
            parsed.total_capacity = cap
            if spots_str.upper() == "FULL":
                parsed.available_spots = 0
                parsed.status = "FULL"
            else:
                parsed.available_spots = int(spots_str)
                registered = cap - parsed.available_spots
                parsed.status = f"OPEN — {registered}/{cap} registered"
        else:
            parsed.missing_fields.extend([
                "available_spots", "total_capacity", "status",
            ])

    asst = _li_after_label(soup, "Assistant Leader Availability")
    if asst is None:
        parsed.missing_fields.append("assistant_leader_availability")
    else:
        parsed.assistant_leader_availability = asst
