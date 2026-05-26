"""Interactive triage TUI for the Mountaineers-trips workflow.

Usage:
  uv run scripts/triage.py                                          # catchup mode: flat queue across all pending digests
  uv run scripts/triage.py docs/mountaineers-trips/digest-YYYY-MM-DD-HHMM.md
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import yaml
from rich.console import Console
from rich.table import Table

from mountaineers.calendar_io import (
    CalendarEvent,
    events_overlapping,
    find_existing_event_id,
    insert_event,
    list_events_in_range,
)
from mountaineers.digest_io import DecisionLines, mark_done, write_decision
from mountaineers.entity import TripBlock, parse_entity_trips
from mountaineers.scheduling import compute_reminder_target, decide_events_for_trip
from mountaineers.wishlist_io import append_to_wishlist

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW_DIR = REPO_ROOT / "docs" / "mountaineers-trips"
WISHLIST_PATH = WORKFLOW_DIR / "_wishlist.md"
INGEST_SUCCESS_STAMP = Path.home() / "Library" / "Logs" / "mountaineers-ingest.last-success"
STALE_THRESHOLD_SECS = 2 * 3600  # cron is hourly; >2h stale = something's off


def _fmt_date(d: date | None) -> str:
    """Display date as 'July 4'. Year is omitted; entity bodies still use ISO."""
    return d.strftime("%B %-d") if d else "?"


def _format_ingest_last_run() -> str:
    if not INGEST_SUCCESS_STAMP.exists():
        return (
            "[yellow]Last successful ingest: no stamp at "
            f"{INGEST_SUCCESS_STAMP} (cron may not have run since this was added)[/yellow]"
        )
    mtime = datetime.fromtimestamp(INGEST_SUCCESS_STAMP.stat().st_mtime)
    secs = int((datetime.now() - mtime).total_seconds())
    if secs < 60:
        ago = f"{secs}s ago"
    elif secs < 3600:
        ago = f"{secs // 60}m ago"
    elif secs < 86400:
        ago = f"{secs // 3600}h{(secs % 3600) // 60}m ago"
    else:
        ago = f"{secs // 86400}d{(secs % 86400) // 3600}h ago"
    color = "yellow" if secs > STALE_THRESHOLD_SECS else "dim"
    return f"[{color}]Last successful ingest: {mtime.strftime('%Y-%m-%d %H:%M')} ({ago})[/{color}]"


def _digest_status(path: Path) -> str | None:
    """Return the `status` field from a digest's frontmatter, or None on parse failure."""
    text = path.read_text()
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---\n", 4)
    if end < 0:
        return None
    try:
        fm = yaml.safe_load(text[4:end]) or {}
    except yaml.YAMLError:
        return None
    return fm.get("status")


def load_with_calendar(
    path: Path,
) -> tuple[str, list[TripBlock], dict[int, list[CalendarEvent]]]:
    """Read digest, parse trips, batch-query the calendar for the union date range,
    return (body, all-trips, per-untriaged-trip-overlap-events)."""
    body = path.read_text()
    trips = parse_entity_trips(body)
    untriaged = [(i, t) for i, t in enumerate(trips) if not t.is_triaged]
    overlap: dict[int, list[CalendarEvent]] = {}
    if untriaged:
        starts: list[date] = [t.trip_date_start for _, t in untriaged if t.trip_date_start is not None]
        ends: list[date] = [t.trip_date_end for _, t in untriaged if t.trip_date_end is not None]
        if starts and ends:
            earliest = min(starts)
            latest = max(ends)
            all_events = list_events_in_range(earliest, latest)
            for idx, trip in untriaged:
                if trip.trip_date_start and trip.trip_date_end:
                    overlap[idx] = events_overlapping(
                        all_events, trip.trip_date_start, trip.trip_date_end
                    )
                else:
                    overlap[idx] = []
    return body, trips, overlap


def render_summary(
    digest_name: str,
    trips: list[TripBlock],
    overlap: dict[int, list[CalendarEvent]],
    console: Console,
) -> None:
    table = Table(title=f"Digest: {digest_name}")
    table.add_column("#", justify="right")
    table.add_column("Trip date")
    table.add_column("Destination")
    table.add_column("Status")
    table.add_column("Overlap", justify="right")
    for i, trip in enumerate(trips):
        if trip.is_triaged:
            row = (
                str(i + 1),
                _fmt_date(trip.trip_date_start),
                trip.destination or "?",
                "[dim]triaged[/dim]",
                "—",
            )
        else:
            row = (
                str(i + 1),
                _fmt_date(trip.trip_date_start),
                trip.destination or "?",
                "untriaged",
                str(len(overlap.get(i, []))),
            )
        table.add_row(*row)
    console.print(table)


def render_trip_detail(
    idx: int,
    total: int,
    trip: TripBlock,
    events: list[CalendarEvent],
    console: Console,
) -> None:
    console.rule(f"Trip {idx + 1} of {total}")
    title = f"{_fmt_date(trip.trip_date_start)} — {trip.destination}" if trip.trip_date_start else trip.destination
    console.print(f"[bold]{title}[/bold]")
    console.print(f"Reg priority:  {trip.registration_open_priority or '—'}")
    console.print(f"Reg non-pri:   {trip.registration_open_non_priority or '—'}")
    if trip.event_url:
        console.print(f"URL:           [link={trip.event_url}]{trip.event_url}[/link]")
    console.print()
    if not events:
        console.print("Calendar overlap: [green]none[/green]")
        return
    console.print(f"Calendar overlap ({len(events)} events):")
    for e in sorted(events, key=lambda x: x.start):
        when = "all-day" if e.is_all_day else f"{e.start.strftime('%H:%M')}–{e.end.strftime('%H:%M')}"
        flags = []
        if e.transparency == "transparent":
            flags.append("transparent")
        if e.recurring:
            flags.append("recurring")
        flag_str = f" [dim]({', '.join(flags)})[/dim]" if flags else ""
        console.print(f"  {when}  {e.summary}{flag_str}")


VALID_KEYS = {"p": "pursue", "P": "pursue+wishlist", "w": "wishlist", "s": "skip", "q": "quit"}


def prompt_decision(console: Console) -> str:
    """Read a single line of input. Return one of: pursue, pursue+wishlist, wishlist, skip, quit."""
    while True:
        console.print(r"[bold]\[p]ursue   \[P]ursue & wishlist   \[w]ishlist   \[s]kip   \[q]uit[/bold] > ", end="")
        try:
            ch = input().strip()
        except EOFError:
            return "quit"
        if ch in VALID_KEYS:
            return VALID_KEYS[ch]
        console.print(f"[red]invalid: {ch!r}[/red]")


def _format_overlap_summary(events: list[CalendarEvent]) -> str:
    if not events:
        return "none"
    bits = []
    for e in events:
        when = "all-day" if e.is_all_day else e.start.strftime("%H:%M")
        bits.append(f"{when} {e.summary}")
    return "; ".join(bits)


def commit_trip(
    digest_path: Path,
    trip: TripBlock,
    overlap_events: list[CalendarEvent],
    decision: str,
    console: Console,
) -> None:
    """Write decision lines into the digest. Side effects depend on decision:

    - skip:            decision lines only.
    - wishlist:        append to _wishlist.md, then write decision lines (no calendar events).
    - pursue:          create the decision's calendar events, then write decision lines.
    - pursue+wishlist: append to _wishlist.md, create the calendar events, then write
                       decision lines (recorded as Decision: pursue, reason captures combo).
    """
    conflict_summary = _format_overlap_summary(overlap_events)
    qual_text = "user reviewed"
    reason = f"user {decision}"

    if decision == "skip":
        lines = DecisionLines(
            calendar_conflict=conflict_summary,
            qualification=qual_text,
            decision=decision,
            decision_reason=reason,
            reminder_target=None,
            calendar_events="none (skipped — decision=skip)",
        )
        body = digest_path.read_text()
        digest_path.write_text(write_decision(body, heading=trip.heading, lines=lines))
        console.print("[green]✓[/green] wrote triage lines (skip)")
        return

    # wishlist + pursue+wishlist both append to _wishlist.md before any digest write.
    if decision in ("wishlist", "pursue+wishlist"):
        if not trip.destination or not trip.event_url:
            console.print(
                f"[red]error[/red]: cannot wishlist trip (heading: {trip.heading}) — "
                f"missing destination or event_url."
            )
            return
        append_to_wishlist(WISHLIST_PATH, trip.destination, trip.event_url)

    if decision == "wishlist":
        lines = DecisionLines(
            calendar_conflict=conflict_summary,
            qualification=qual_text,
            decision="wishlist",
            decision_reason=reason,
            reminder_target=None,
            calendar_events="none (wishlisted — decision=wishlist)",
        )
        body = digest_path.read_text()
        digest_path.write_text(write_decision(body, heading=trip.heading, lines=lines))
        console.print("[green]✓[/green] wrote triage lines (wishlist) + appended to _wishlist.md")
        return

    # decision is "pursue" or "pursue+wishlist" — both go through decide_events_for_trip.
    target = compute_reminder_target(trip)
    # Hard-code "pursue" here: scheduling.decide_events_for_trip's guard only
    # accepts "pursue", so the combo keystroke needs the substitution.
    block_for_specs = replace(trip, reminder_target=target, decision="pursue")
    specs = decide_events_for_trip(block_for_specs)
    if not specs:
        console.print(
            f"[red]error[/red]: decide_events_for_trip returned no specs for "
            f"{trip.destination} (likely missing trip_date_start/end or event_url). "
            f"Skipping calendar event creation; writing decision lines without IDs."
        )
        event_ids: list[str] = []
    else:
        event_ids = []
        for spec in specs:
            if spec.all_day:
                assert spec.start_date is not None, "all-day EventSpec must have start_date"
                on_date = spec.start_date
            else:
                assert spec.start is not None, "timed EventSpec must have start"
                on_date = spec.start.date()
            existing = find_existing_event_id(on_date=on_date, summary_exact=spec.title)
            if existing:
                console.print(f"  reused {spec.kind}: {existing}")
                event_ids.append(existing)
            else:
                new_id = insert_event(spec)
                console.print(f"  created {spec.kind}: {new_id}")
                event_ids.append(new_id)

    lines = DecisionLines(
        calendar_conflict=conflict_summary,
        qualification=qual_text,
        decision="pursue",
        decision_reason=reason,
        reminder_target=target,
        calendar_events=", ".join(event_ids) if event_ids else "(no events created — see error above)",
    )
    body = digest_path.read_text()
    digest_path.write_text(write_decision(body, heading=trip.heading, lines=lines))
    suffix = " + appended to _wishlist.md" if decision == "pursue+wishlist" else ""
    console.print(f"[green]✓[/green] wrote triage lines + {len(event_ids)} calendar events{suffix}")


def process_digest(path: Path, console: Console) -> str:
    """Run the interactive triage wizard for a single digest.

    Returns one of:
      "done"        — wizard completed (all trips triaged, mark_done called)
      "aborted"     — user hit q mid-flow
      "already_done" — all trips were already triaged on entry
    """
    _, trips, overlap = load_with_calendar(path)
    render_summary(path.name, trips, overlap, console)
    untriaged = [(i, t) for i, t in enumerate(trips) if not t.is_triaged]
    if not untriaged:
        # All trips triaged. Flip status to done if it isn't already.
        if trips:
            mark_done(path)
        console.print("\n[bold green]All trips already triaged.[/bold green]")
        return "already_done"

    console.print("\n[bold]Press Enter to begin review, q to quit.[/bold] ", end="")
    try:
        first = input().strip().lower()
    except EOFError:
        return "aborted"
    if first == "q":
        return "aborted"

    completed_count = 0
    for idx, trip in untriaged:
        render_trip_detail(idx, len(trips), trip, overlap.get(idx, []), console)
        decision = prompt_decision(console)
        if decision == "quit":
            console.print(
                f"\n[yellow]Aborted.[/yellow] {completed_count}/{len(untriaged)} trips triaged. "
                f"Re-run scripts/triage.py {path} to finish."
            )
            return "aborted"
        commit_trip(path, trip, overlap.get(idx, []), decision, console)
        completed_count += 1
        console.print()

    mark_done(path)
    console.print(
        f"\n[bold green]Done.[/bold green] {completed_count} trips triaged. "
        f"Frontmatter flipped to status=done."
    )
    return "done"


def gather_pending(
    workflow_dir: Path, console: Console
) -> tuple[list[tuple[Path, TripBlock, list[CalendarEvent]]], dict[Path, int]]:
    """Scan workflow_dir for not-done digests and return a flat queue of untriaged trips.

    Side-effect: any digest whose trips are all already triaged is mark_done'd here, so
    the caller only sees genuinely-pending work.

    Returns (queue, untriaged_count_by_digest):
      queue: list of (digest_path, trip, overlap_events) sorted by trip_date_start
      untriaged_count_by_digest: starting count per digest, for tracking when to mark_done
    """
    candidates = sorted(
        [p for p in workflow_dir.glob("digest-*.md") if _digest_status(p) != "done"],
        key=lambda p: p.name,
    )

    per_digest: list[tuple[Path, list[TripBlock]]] = []
    for path in candidates:
        body = path.read_text()
        trips = parse_entity_trips(body)
        untriaged = [t for t in trips if not t.is_triaged]
        if not untriaged:
            if trips:
                mark_done(path)
                console.print(f"[dim]{path.name}: already fully triaged → marked done[/dim]")
            continue
        per_digest.append((path, untriaged))

    if not per_digest:
        return [], {}

    starts: list[date] = []
    ends: list[date] = []
    for _, untriaged in per_digest:
        for trip in untriaged:
            if trip.trip_date_start:
                starts.append(trip.trip_date_start)
            if trip.trip_date_end:
                ends.append(trip.trip_date_end)

    all_events: list[CalendarEvent] = []
    if starts and ends:
        all_events = list_events_in_range(min(starts), max(ends))

    queue: list[tuple[Path, TripBlock, list[CalendarEvent]]] = []
    counts: dict[Path, int] = {}
    for path, untriaged in per_digest:
        counts[path] = len(untriaged)
        for trip in untriaged:
            if trip.trip_date_start and trip.trip_date_end:
                overlap = events_overlapping(all_events, trip.trip_date_start, trip.trip_date_end)
            else:
                overlap = []
            queue.append((path, trip, overlap))

    queue.sort(key=lambda q: (q[1].trip_date_start is None, q[1].trip_date_start or date.max))
    return queue, counts


def render_pending_overview(
    queue: list[tuple[Path, TripBlock, list[CalendarEvent]]], console: Console
) -> None:
    table = Table(title=f"{len(queue)} trips pending triage")
    table.add_column("#", justify="right")
    table.add_column("Trip date")
    table.add_column("Destination")
    table.add_column("Overlap", justify="right")
    for n, (_, trip, overlap) in enumerate(queue, start=1):
        table.add_row(
            str(n),
            _fmt_date(trip.trip_date_start),
            trip.destination or "?",
            str(len(overlap)),
        )
    console.print(table)


def process_pending_queue(
    queue: list[tuple[Path, TripBlock, list[CalendarEvent]]],
    counts: dict[Path, int],
    console: Console,
) -> None:
    render_pending_overview(queue, console)

    console.print("\n[bold]Press Enter to begin review, q to quit.[/bold] ", end="")
    try:
        first = input().strip().lower()
    except EOFError:
        return
    if first == "q":
        return

    remaining = dict(counts)
    completed = 0
    total = len(queue)
    for n, (path, trip, overlap) in enumerate(queue, start=1):
        render_trip_detail(n - 1, total, trip, overlap, console)
        decision = prompt_decision(console)
        if decision == "quit":
            console.print(
                f"\n[yellow]Aborted.[/yellow] {completed}/{total} trips triaged. "
                f"Re-run scripts/triage.py to finish."
            )
            return
        commit_trip(path, trip, overlap, decision, console)
        completed += 1
        remaining[path] -= 1
        if remaining[path] == 0:
            mark_done(path)
            console.print(f"  [dim]→ {path.name} marked done[/dim]")
        console.print()

    console.print(f"\n[bold green]Done.[/bold green] {completed} trips triaged.")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Triage a Mountaineers digest interactively.")
    p.add_argument(
        "digest",
        nargs="?",
        type=Path,
        default=None,
        help="Path to the digest .md file (omit to process all pending digests)",
    )
    args = p.parse_args(argv)
    console = Console()
    console.print(_format_ingest_last_run())

    if args.digest is not None:
        if not args.digest.exists():
            print(f"error: {args.digest} does not exist", file=sys.stderr)
            return 2
        process_digest(args.digest, console)
        return 0

    queue, counts = gather_pending(WORKFLOW_DIR, console)
    if not queue:
        console.print("No digests pending triage.")
        return 0
    process_pending_queue(queue, counts, console)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
