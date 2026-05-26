# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo does

Python ingest + triage TUI (`scripts/`) — pulls trip notification emails from Gmail, parses each linked event page on `mountaineers.org`, writes a per-digest Markdown file under `docs/mountaineers-trips/`, and provides a Rich-based TUI that walks each trip and creates Google Calendar events per the user's keystroke decision.

`workers/` contains an unrelated side project that's parked in this repo; it's self-contained and out of scope for the triage workflow. Don't reference it from the Python side, and don't unify them.

## Authoritative workflow docs

`docs/mountaineers-trips/README.md` documents the triage *mechanics*: the digest-file format, the `inbox` → `triaged` → `done` lifecycle, the frontmatter schema, and exactly what each `triage.py` keystroke writes to the file and the calendar. It is mechanics only — it deliberately carries no judgment heuristics about which trips to choose. Re-read it before changing what ingest writes or what a keystroke does.

## Common commands

Python tooling uses `uv` and the project's `.venv` — never bare `python`/`pip`.

```bash
# Run the test suite (pytest config in pyproject.toml, testpaths = scripts/tests)
uv run pytest

# Run a single test
uv run pytest scripts/tests/test_scheduling.py::test_compute_reminder_target_uses_non_priority

# Ingest new per-trip notifications (also invoked by the SwiftBar plugin every 5 min).
# Searches the last 14d by default; already-ingested trips are skipped.
uv run scripts/ingest.py [--since 14d]

# Run the triage TUI — catchup mode across all pending digests
uv run scripts/triage.py

# Triage a specific digest
uv run scripts/triage.py docs/mountaineers-trips/digest-YYYY-MM-DD-HHMM.md

# Find digests in a specific stage
grep -l "status: triaged" docs/mountaineers-trips/*.md
```

## Architecture — Python side

All Python modules in `scripts/mountaineers/` are deliberately layered by what they touch:

| Module | Responsibility | I/O |
|---|---|---|
| `auth.py` | OAuth + token persistence for Google APIs | Local files (`gmail-oauth.json`, `token.json`) |
| `event_parser.py` | Scrapes a mountaineers.org event page into `ParsedTrip` | HTTP (BeautifulSoup) |
| `entity.py` | Renders / parses trip subsections inside digest Markdown | None (pure) |
| `digest_io.py` | Reads/writes the digest Markdown file in place | Local files |
| `wishlist_io.py` | Appends to `_wishlist.md` | Local file |
| `scheduling.py` | Maps a user decision → list of `EventSpec` (the decision→events rule) | None (pure) |
| `calendar_io.py` | The only module that imports `googleapiclient` for Calendar; reads conflicts and writes events | Google Calendar API |

`scripts/ingest.py` is the entry point that uses `event_parser` + `entity` + `auth`. `scripts/triage.py` orchestrates `digest_io` + `scheduling` + `calendar_io` + `wishlist_io` and is the only file that talks to the user.

Key invariants:

- **The decision→events rule lives in `scheduling.py::decide_events_for_trip`.** Every `pursue` decision produces exactly two events (a trip-day tag + a registration reminder). Don't reimplement this elsewhere. The workflow README's "triaged" section describes the two events.
- **`calendar_io.py` writes to `primary` only; it reads from primary + secondary calendars** listed in `SECONDARY_READ_CALENDAR_IDS`. Touching the I/O surface here without updating `test_calendar_io.py` is called out as a "Bad" in the workflow README.
- **`digest_io.write_decision` / `mark_done` are round-trip-preserving in-place edits** of the digest Markdown — they must leave unrelated content untouched. This is the contract; tests in `test_digest_io.py` lock it.
- **Triage commits per keystroke** (writes the decision lines + creates the calendar events before advancing). A mid-flow crash never loses prior decisions.

## SwiftBar plugin

`scripts/swiftbar/mountaineers.5m.py` is a SwiftBar menu-bar plugin that runs `ingest.py --since 1d` every 5 minutes, counts pending trips across all non-`done` digests, and writes a success stamp to `~/Library/Logs/mountaineers-ingest.last-success`. The triage TUI reads that stamp to show "Last successful ingest: Nh ago" — if you change either side, keep them in sync.

## Repo-specific gotchas

- **`docs/mountaineers-trips/digest-*.md` is gitignored.** These are the per-run digest entities — they're operational data, not tracked source. Templates and the README are tracked; individual digests are not.
- **The Gmail MCP strips HTML**, so the workflow's ingest uses the Gmail API directly (OAuth, `format=full`) to extract anchor hrefs. The "use the MCP" instinct is wrong here.
- **Date discrepancies between digest text and event page are surfaced, not normalized.** Both dates appear in the trip subsection and TUI; the user decides. Don't add silent normalization.
