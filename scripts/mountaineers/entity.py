"""Entity-body rendering helpers.

These helpers are shared between ingest.py (writes parsed trip subsections at
ingest time) and triage.py (which uses parse_entity_trips to walk a digest
and TripBlock to model each trip subsection).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

from mountaineers.event_parser import ParsedTrip


def render_trip_subsection(trip: ParsedTrip) -> str:
    """Render one trip into a Markdown subsection.

    The subsection heading uses ISO start-date so triage queries can grep
    by date prefix. Field names match the README's parsed-stage spec.
    """
    if trip.trip_date_start is None or trip.destination is None:
        # Fall back to URL-based heading so the entity at least lists the trip.
        heading_date = trip.trip_date_start.isoformat() if trip.trip_date_start else "unknown-date"
        heading_dest = trip.destination or "(unknown destination)"
    else:
        heading_date = trip.trip_date_start.isoformat()
        heading_dest = trip.destination

    lines: list[str] = [f"### {heading_date} — {heading_dest}", ""]

    def add(label: str, value: str | None) -> None:
        if value is not None and value != "":
            lines.append(f"- **{label}:** {value}")

    add("Destination", trip.destination)
    add("Trip type", trip.trip_type)
    add("Trip date", trip.trip_date_raw)
    add("Leader", trip.leader)
    add("Event URL", trip.event_url)
    add("Mileage", trip.mileage)
    add("Elevation gain", trip.elevation_gain)
    add("Difficulty", trip.difficulty)
    add("Status", trip.status)
    add("Registration opens (priority)", trip.registration_open_priority)
    add("Registration opens (non-priority)", trip.registration_open_non_priority)
    add("Registration closes", trip.registration_closed)
    add("Permission required", "Yes" if trip.permission_required else "No")
    if trip.prerequisites:
        add("Prerequisites", " OR ".join(trip.prerequisites))
    else:
        add("Prerequisites", "None")

    if trip.leaders_notes:
        # Parser flattens HTML paragraphs to single \n-separated lines, so
        # "first paragraph" here is the first line. The leader-framing signal
        # used by triage ("primarily for students…") always sits in the lead
        # paragraph; later paragraphs are gear/logistics noise we don't need.
        first_para = trip.leaders_notes.split("\n", 1)[0]
        lines.append("")
        lines.append("**Leader's notes:**")
        lines.append("")
        lines.append(first_para)
        lines.append("")

    if trip.missing_fields:
        lines.append(f"- **Parse:** INCOMPLETE — missing: {', '.join(trip.missing_fields)}")
    else:
        lines.append("- **Parse:** OK")

    return "\n".join(lines) + "\n"


def render_trips_section(trips: list[ParsedTrip]) -> str:
    """Render the full `## Trips` section: heading + each subsection."""
    out = ["## Trips", ""]
    for trip in trips:
        out.append(render_trip_subsection(trip))
    return "\n".join(out)


def write_calendar_events_line(body: str, *, heading: str, line: str) -> str:
    """Insert (or replace) a `**Calendar events:**` block in a trip subsection.

    `heading` must be the full Markdown heading line (e.g. `### 2026-05-02 — Trip Name`).
    `line` is the calendar-events block, including the leading `**Calendar events:**` label.
    The block is placed immediately after the matching subsection's `**Parse:**` line.
    If a `**Calendar events:**` block already exists in that subsection, it's replaced.
    """
    lines = body.splitlines(keepends=False)
    out: list[str] = []
    in_target = False
    inserted = False
    skip_existing = False
    target_marker = heading.strip()

    for ln in lines:
        if ln.strip() == target_marker:
            in_target = True
            out.append(ln)
            continue
        if in_target and ln.startswith("### "):
            # Reached the next subsection without seeing **Parse:** — write the
            # line at the boundary so it lives within the target subsection.
            if not inserted:
                if out and out[-1] != "":
                    out.append("")
                out.extend(line.splitlines())
                out.append("")
                inserted = True
            in_target = False
        if in_target and skip_existing:
            # Currently consuming a previously-written **Calendar events:** block.
            if ln.startswith("- ") and not ln.lstrip("-").lstrip().startswith("*"):
                # Continuation list item under the old block — skip it.
                continue
            if ln.startswith("  - "):
                # Indented continuation of a multi-line **Calendar events:** block.
                continue
            skip_existing = False
        if in_target and ln.startswith("**Calendar events:**"):
            skip_existing = True
            continue
        if in_target and ln.startswith("- **Parse:**"):
            out.append(ln)
            out.append("")
            out.extend(line.splitlines())
            inserted = True
            in_target = False
            continue
        out.append(ln)

    if in_target and not inserted:
        if out and out[-1] != "":
            out.append("")
        out.extend(line.splitlines())

    return "\n".join(out) + ("\n" if body.endswith("\n") else "")


@dataclass
class TripBlock:
    """One `### {date} — {destination}` subsection's data, as needed by triage.py."""
    heading: str
    destination: str | None
    trip_date_start: date | None
    trip_date_end: date | None
    event_url: str | None
    decision: str | None
    reminder_target: date | None
    registration_open_priority: str | None
    registration_open_non_priority: str | None
    is_triaged: bool = False
    decision_kind: str | None = None
    calendar_events: str | None = None


def _extract_field(body: str, label: str) -> str | None:
    m = re.search(rf"^- \*\*{re.escape(label)}:\*\*\s*(.+)$", body, re.MULTILINE)
    return m.group(1).strip() if m else None


def _parse_iso_date(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return date.fromisoformat(s.strip())
    except ValueError:
        return None


def parse_entity_trips(body: str) -> list[TripBlock]:
    """Split an entity body into TripBlock dataclasses, one per `### ` heading
    under the `## Trips` section."""
    # Locate the `## Trips` header and slice from there.
    trips_match = re.search(r"^## Trips\s*$", body, re.MULTILINE)
    if trips_match is None:
        return []
    after_trips = body[trips_match.end():]
    # End the section at the next `## ` header, if any.
    end_match = re.search(r"^## ", after_trips, re.MULTILINE)
    section = after_trips[: end_match.start()] if end_match else after_trips

    # Split into per-subsection chunks.
    chunks = re.split(r"^(### .+)$", section, flags=re.MULTILINE)
    out: list[TripBlock] = []
    # chunks: ['', heading1, body1, heading2, body2, ...]
    for i in range(1, len(chunks), 2):
        heading = chunks[i].strip()
        sub_body = chunks[i + 1] if i + 1 < len(chunks) else ""
        # Heading shape: "### YYYY-MM-DD — Destination"
        m = re.match(r"^### (\d{4}-\d{2}-\d{2})\s+—\s+(.+)$", heading)
        start_date = _parse_iso_date(m.group(1)) if m else None
        # Trip date raw line may have a range — read it for end_date.
        trip_date_raw = _extract_field(sub_body, "Trip date")
        end_date = start_date
        if trip_date_raw and "—" in trip_date_raw:
            tail = trip_date_raw.partition("—")[2].strip()
            tm = re.search(r"(?P<dow>\w{3}),\s+(?P<month>\w{3})\s+(?P<day>\d{1,2}),\s+(?P<year>\d{4})", tail)
            if tm:
                end_date = datetime.strptime(
                    f"{tm['month']} {tm['day']} {tm['year']}", "%b %d %Y"
                ).date()
        decision = _extract_field(sub_body, "Decision")
        decision_kind: str | None = None
        if decision:
            decision_kind = decision.split()[0].lower() if decision.strip() else None
        out.append(TripBlock(
            heading=heading,
            destination=_extract_field(sub_body, "Destination") or (m.group(2) if m else None),
            trip_date_start=start_date,
            trip_date_end=end_date,
            event_url=_extract_field(sub_body, "Event URL"),
            decision=decision,
            reminder_target=_parse_iso_date(_extract_field(sub_body, "Reminder target")),
            registration_open_priority=_extract_field(sub_body, "Registration opens (priority)"),
            registration_open_non_priority=_extract_field(sub_body, "Registration opens (non-priority)"),
            is_triaged=decision is not None,
            decision_kind=decision_kind,
            calendar_events=_extract_field(sub_body, "Calendar events"),
        ))
    return out
