"""One-shot: rename legacy 🏔️ Mountaineers event titles to the new TRIP/REG format.

Old format (one of):
  🏔️ Mountaineers — <dest> (trip day)
  🏔️ Mountaineers — <dest> (trip)
  🏔️ Mountaineers — <dest> (registration opens)

New format:
  🏔️ TRIP · <dest>           (both trip-day and trip)
  🏔️ REG · <dest>            (registration opens)

Source of event IDs is the digest files' `**Calendar events:** id1, id2` lines —
not a calendar-wide search — so this only touches events created by triage.

Usage:
  uv run scripts/rename_legacy_event_titles.py            # dry-run, prints would-be changes
  uv run scripts/rename_legacy_event_titles.py --apply    # actually patch the events
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from mountaineers.auth import load_credentials
from mountaineers.calendar_io import PRIMARY_CALENDAR_ID

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW_DIR = REPO_ROOT / "docs" / "mountaineers-trips"
ARCHIVE_DIR = WORKFLOW_DIR / "_archive"

CAL_EVENTS_RE = re.compile(r"^- \*\*Calendar events:\*\*\s*(.+)$", re.MULTILINE)
ID_TOKEN_RE = re.compile(r"^[a-z0-9_]+$")

LEGACY_TRIP_RE = re.compile(r"^🏔️ Mountaineers — (?P<dest>.+) \((?:trip day|trip)\)$")
LEGACY_REG_RE = re.compile(r"^🏔️ Mountaineers — (?P<dest>.+) \(registration opens\)$")


def collect_event_ids(*dirs: Path) -> set[str]:
    """Read every `**Calendar events:**` line and return the set of event IDs.

    Skips placeholder values like `none (skipped — decision=skip)` by
    requiring each token match the Google event-ID shape.
    """
    ids: set[str] = set()
    for d in dirs:
        if not d.exists():
            continue
        for md in d.glob("*.md"):
            text = md.read_text()
            for m in CAL_EVENTS_RE.finditer(text):
                for tok in (s.strip() for s in m.group(1).split(",")):
                    if ID_TOKEN_RE.match(tok):
                        ids.add(tok)
    return ids


def rewrite_title(old: str) -> str | None:
    """Return the new title, or None if the old title doesn't need rewriting."""
    m = LEGACY_TRIP_RE.match(old)
    if m:
        return f"🏔️ TRIP · {m['dest']}"
    m = LEGACY_REG_RE.match(old)
    if m:
        return f"🏔️ REG · {m['dest']}"
    return None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply", action="store_true", help="Actually patch events (default: dry-run)")
    args = p.parse_args(argv)

    ids = sorted(collect_event_ids(WORKFLOW_DIR, ARCHIVE_DIR))
    print(f"Found {len(ids)} event IDs in digest files.")
    if not ids:
        return 0

    creds = load_credentials()
    svc = build("calendar", "v3", credentials=creds, cache_discovery=False)

    renamed = 0
    skipped_already = 0
    skipped_unmatched = 0
    missing = 0
    for eid in ids:
        try:
            evt = svc.events().get(calendarId=PRIMARY_CALENDAR_ID, eventId=eid).execute()
        except HttpError as exc:
            if exc.resp.status in (404, 410):
                missing += 1
                print(f"  [missing] {eid} (404/410 — likely deleted)")
                continue
            raise

        old_title = evt.get("summary", "")
        new_title = rewrite_title(old_title)
        if new_title is None:
            if old_title.startswith("🏔️ TRIP · ") or old_title.startswith("🏔️ REG · "):
                skipped_already += 1
            else:
                skipped_unmatched += 1
                print(f"  [unmatched] {eid}: {old_title!r}")
            continue

        if args.apply:
            svc.events().patch(
                calendarId=PRIMARY_CALENDAR_ID, eventId=eid, body={"summary": new_title}
            ).execute()
            print(f"  [renamed] {eid}: {old_title!r} → {new_title!r}")
        else:
            print(f"  [would rename] {eid}: {old_title!r} → {new_title!r}")
        renamed += 1

    verb = "renamed" if args.apply else "would rename"
    print(
        f"\nSummary: {verb} {renamed}, already-new {skipped_already}, "
        f"unmatched-format {skipped_unmatched}, missing {missing}."
    )
    if not args.apply and renamed:
        print("Re-run with --apply to actually patch these events.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
