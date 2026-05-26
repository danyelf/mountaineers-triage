# Mountaineers triage

A Gmail-driven workflow for deciding which Mountaineers club trips to register
for. Pulls per-trip notification emails, parses each linked event page on
`mountaineers.org`, and walks the trips one-by-one in an interactive Rich TUI
that creates Google Calendar events per a keystroke decision.

Single-user tool. Configurable enough to fork for your own use — see
[Setup](#setup) below.

## What it does

1. **Ingest** — `scripts/ingest.py` pulls new `New Mountaineers ... Added`
   notification emails from Gmail (via OAuth), fetches each linked event page
   on `mountaineers.org`, and writes a per-batch digest Markdown file under
   `docs/mountaineers-trips/` with parser-extracted fields per trip.
2. **Triage** — `scripts/triage.py` walks each new trip in a Rich TUI,
   showing overlapping calendar events and parsed trip details. A single
   keystroke records the decision (`p`ursue / `P`ursue+wishlist / `w`ishlist /
   `s`kip) and creates the calendar events the decision implies. State commits
   per keystroke; a crash mid-flow loses no work.
3. **Wishlist** — `_wishlist.md` accumulates trips you might want to chase
   later but didn't pursue.

The TUI never decides *for* you — it shows the parsed trip and any overlapping
calendar events, and you press one key per trip. For the file-level mechanics
(digest format, what each keystroke writes), see
[`docs/mountaineers-trips/README.md`](docs/mountaineers-trips/README.md).

## How decisions become calendar events

Each triage keystroke maps to a fixed set of effects:

| Decision          | Key | Trip-day tag | Registration reminder | Wishlist row |
|-------------------|-----|:------------:|:---------------------:|:------------:|
| Pursue            | `p` |      ✓       |           ✓           |      —       |
| Pursue + wishlist | `P` |      ✓       |           ✓           |      ✓       |
| Wishlist          | `w` |      —       |           —           |      ✓       |
| Skip              | `s` |      —       |           —           |      —       |

So both calendar events appear only on a `pursue` (or `pursue+wishlist`)
decision; `wishlist` and `skip` create none. The two events are:

- **Trip-day tag** — titled `🏔️ TRIP · <destination>`, marked *tentative*: a
  non-committal "this is a possibility" marker on the trip date(s). A
  single-day trip gets a 30-minute 7:00 AM event; a multi-day trip gets an
  all-day span marked *free* so it doesn't block those days.
- **Registration reminder** — titled `🏔️ REG · <destination>`, marked
  *confirmed* and *busy*: a 30-minute event on the day registration opens for
  the cohort you qualify for (priority vs. non-priority), at the listed open
  time — or 9:00 AM if only a date is given. This is the actionable one: when
  it fires, go register.

Both events carry the trip's event-page URL in their description. The logic is
codified in `scripts/mountaineers/scheduling.py::decide_events_for_trip`.

## Daily use

After [Setup](#setup), it's two commands:

```bash
uv run scripts/ingest.py   # pull new trips from your inbox into a digest
uv run scripts/triage.py   # read them and decide p / P / w / s on each
```

That's the whole loop. Run `ingest` whenever you want to check for new trips,
then `triage` to walk them.

Details:

```bash
# ingest searches the last 14 days by default; already-ingested trips are
# skipped, so re-running is cheap. Widen or narrow the window with --since:
uv run scripts/ingest.py --since 30d

# triage walks every pending digest in date order. To do just one:
uv run scripts/triage.py docs/mountaineers-trips/digest-YYYY-MM-DD-HHMM.md
```

Tests:

```bash
uv run pytest
```

## Setup

End-to-end first-run guide for a fresh user.

### What you need

- A Mountaineers club account that receives "New Mountaineers ... Added" trip
  notification emails from `noreply@mountaineers.org`.
- A Google account where you want trip events to land (typically the same
  account that receives those emails).
- macOS or Linux. Python 3.11+ (3.12 recommended). [`uv`](https://docs.astral.sh/uv/)
  for dependency / venv management.

### 1. Get the code

```bash
git clone <this-repo> mountaineer-events
cd mountaineer-events
uv sync
```

### 2. Create a Google OAuth client

The script needs OAuth credentials so it can read your Gmail and write to your
Calendar. You create these once in your own Google Cloud project — they live
only on your laptop.

1. Go to <https://console.cloud.google.com/> and create a project (any name).
2. **APIs & Services → Library** → enable:
   - **Gmail API**
   - **Google Calendar API**
3. **APIs & Services → OAuth consent screen**:
   - User type: **External**.
   - App name, support email: anything. Save.
   - **Test users**: add your own Google email address. (Leaving the app in
     "Testing" mode is fine — you don't need to publish it.)
4. **APIs & Services → Credentials → Create Credentials → OAuth client ID**:
   - Application type: **Desktop app**.
   - Name: anything (e.g. "mountaineers-triage").
   - Click **Create**, then **Download JSON**.
5. Save the downloaded file as `gmail-oauth.json` at the repo root (this path
   is gitignored).

### 3. Configure

Copy the example config and edit it:

```bash
cp config.example.toml config.toml
```

Open `config.toml` and adjust:

- `local_tz` — your IANA timezone. Defaults to `America/Los_Angeles` (Seattle).
- `secondary_read_calendars` — Google Calendar IDs of any *additional*
  calendars you want the script to check for conflicts before scheduling a
  trip. Leave empty if you only use one calendar. To find a calendar ID:
  <https://calendar.google.com> → Settings → click the calendar in the left
  sidebar → "Integrate calendar" → **Calendar ID**.
- `gmail_subject_query` — leave alone unless Mountaineers changes the subject
  line on their notification emails.

`config.toml` is gitignored so your edits stay local.

### 4. First-run authorization

Run any command that touches Google. The first call opens a browser window
asking you to authorize the OAuth client for Gmail (read-only) and Calendar
(events). After you click through, `token.json` is written at the repo root
and subsequent runs use it silently.

```bash
uv run scripts/ingest.py --since 14d
```

If the authorization fails ("App not verified" etc.), confirm your own email
address is listed under **OAuth consent screen → Test users**.

### 5. SwiftBar plugin (macOS-only, optional)

`scripts/swiftbar/mountaineers.5m.py` is a SwiftBar menu-bar plugin that runs
ingest every 5 minutes. It has the previous user's paths hardcoded near the
top:

```python
REPO = Path("/Users/danyel/code/MISC/gmail-mountaineer-events")
UV = "/Users/danyel/.local/bin/uv"
```

Edit those to match your install, then symlink the file into your SwiftBar
plugin directory.

## Troubleshooting

- **`error: OAuth client file not found at .../gmail-oauth.json`** — Setup
  step 2.
- **`error: config file not found at .../config.toml`** — Setup step 3.
- **`error: OAuth refresh failed and stdin is not a TTY`** — your saved token
  expired and the script is running from launchd / cron, where it can't open
  a browser. Re-run from a terminal once: `uv run scripts/ingest.py`.
- **No trips found by `ingest`** — confirm your Gmail has at least one
  message matching `subject:"New Mountaineers" subject:"Added"`. The
  Mountaineers send these per trip you've been added to; if you haven't been
  added to any trips in a while, there's nothing to ingest.

## Further reading

- [`docs/mountaineers-trips/README.md`](docs/mountaineers-trips/README.md) —
  the triage mechanics in detail: the digest-file format, the
  `inbox` → `triaged` → `done` lifecycle, and exactly what each keystroke
  writes to the file and the calendar.
- [`CLAUDE.md`](CLAUDE.md) — architecture notes for AI assistants working in
  this repo.
