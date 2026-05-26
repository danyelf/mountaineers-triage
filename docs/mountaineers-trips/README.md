# Triage mechanics

How the per-digest files under `docs/mountaineers-trips/` are produced and
consumed. `scripts/ingest.py` writes them; `scripts/triage.py` walks them and
turns your keystrokes into calendar events. This doc describes what each step
does to the files and your calendar — not *which* trips to choose; that's
your call.

## Digest files

One Markdown file per ingest batch, named `digest-YYYY-MM-DD-HHMM.md` (the
time the batch was ingested). These are operational data and are gitignored.

A `status:` frontmatter field tracks where each file is:

```
inbox  →  triaged  →  done
```

### inbox — written by ingest

`uv run scripts/ingest.py` pulls matching Gmail notifications,
fetches each linked `mountaineers.org` event page, parses it, and writes a
digest file containing:

- frontmatter (see [Frontmatter](#frontmatter))
- `## Source` — the raw email text, preserved verbatim
- `## Source URLs` — one trip URL per line
- `## Trips` — one `### {date} — {destination}` subsection per URL, each with
  the parsed fields and a `**Parse:** OK` or `**Parse:** INCOMPLETE — missing:
  …` line

### triaged — you keystroke each trip

`uv run scripts/triage.py` (all pending digests) or
`uv run scripts/triage.py <file>` (one digest).

For each trip the TUI shows the parsed details and every calendar event
overlapping the trip's dates, then prompts:

```
[p]ursue · [P]ursue & wishlist · [w]ishlist · [s]kip · [q]uit
```

Each keystroke commits immediately — it writes decision lines into that trip's
subsection and creates any calendar events before advancing, so quitting or
crashing mid-digest never loses earlier decisions. `q` leaves the file at
`triaged`; re-running resumes at the first untriaged trip.

What each key does:

| Key | Decision          | Calendar events                       | Wishlist row |
|-----|-------------------|---------------------------------------|:------------:|
| `p` | pursue            | trip-day tag + registration reminder  |      —       |
| `P` | pursue + wishlist | trip-day tag + registration reminder  |      ✓       |
| `w` | wishlist          | none                                  |      ✓       |
| `s` | skip              | none                                  |      —       |

The two calendar events created on a pursue:

- **Trip-day tag** (`🏔️ TRIP · <destination>`, tentative) — a possibility
  marker on the trip date(s). Single-day trip: a 30-minute 7:00 AM event.
  Multi-day trip: an all-day span marked *free* so it doesn't block the days.
- **Registration reminder** (`🏔️ REG · <destination>`, confirmed/busy) — a
  30-minute event on the day registration opens, at the listed open time (or
  9:00 AM if the page gives only a date). This is the actionable one: when it
  fires, go register.

Both events carry the trip's event-page URL in their description. The logic is
in `scripts/mountaineers/scheduling.py::decide_events_for_trip`.

Each triaged trip subsection gets these lines written into it:

- `**Calendar conflict:**` — `none`, or a one-line summary of the overlapping
  events
- `**Qualification:**` — literal `user reviewed`
- `**Decision:**` — `pursue` / `skip` / `wishlist`, with the keystroke in the
  reason (`pursue+wishlist` records `Decision: pursue — user pursue+wishlist`)
- `**Reminder target:**` — the resolved registration date (only on pursue)
- `**Calendar events:**` — the created event IDs, or a `none (…)` note

If a trip's date in the digest text and on the event page disagree, both are
shown — nothing is silently normalized.

### done — after the last trip

Once every trip has a decision, the TUI sets `status: done`, stamps
`completed:`, and prepends a one-line `N pursued, M skipped, K wishlisted`
summary to the body. (`P` counts as pursued; `_wishlist.md` is the canonical
wishlist.)

## Frontmatter

| Field | Set by | Meaning |
|-------|--------|---------|
| `title` | ingest | Human-readable digest name |
| `status` | ingest / triage | `inbox` → `triaged` → `done` |
| `source` | ingest | Where the digest came from (Gmail query/label) |
| `completed` | triage (on done) | ISO 8601 UTC timestamp |
| `digest_date` | ingest | Date the notifications were ingested |
| `gmail_thread_id` / `gmail_message_ids` | ingest | Source email reference(s) |

## The wishlist

`[w]` and `[P]` append a `Destination | Trip URL` row to
`docs/mountaineers-trips/_wishlist.md`. It's append-only with no dedup —
hand-edit to taste.

## Finding digests by stage

```bash
grep -l "status: triaged" docs/mountaineers-trips/*.md
```

## Digest template

```yaml
---
title: Digest name here
status: inbox
source:
completed:
digest_date:
gmail_thread_id:
---

Brief description of this digest.
```
