#!/usr/bin/env python3
"""SwiftBar plugin: poll Gmail for new Mountaineers trips, show pending in menu bar.

Filename embeds refresh interval (every 5 minutes). Drop this directory into
SwiftBar's plugin folder (or set the plugin folder to this directory).

Stdlib only — no venv dependency.
"""
from __future__ import annotations

import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

REPO = Path("/Users/danyel/code/MISC/gmail-mountaineer-events")
UV = "/Users/danyel/.local/bin/uv"
OPEN_TRIAGE = REPO / "scripts/swiftbar/open_triage.sh"
DIGEST_DIR = REPO / "docs/mountaineers-trips"
CACHE_DIR = Path("/tmp/mountaineers-swiftbar")
LAST_COUNT_FILE = CACHE_DIR / "last_count"
# Shared with the launchd wrapper; triage reads this to display "last run".
STAMP_FILE = Path.home() / "Library/Logs/mountaineers-ingest.last-success"

_FM_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)
_STATUS_RE = re.compile(r"^status:\s*(\S+)", re.MULTILINE)


def poll_gmail() -> tuple[bool, str]:
    try:
        r = subprocess.run(
            [UV, "run", "scripts/ingest.py", "--since", "1d"],
            cwd=REPO, capture_output=True, text=True, timeout=60,
        )
    except subprocess.TimeoutExpired:
        return False, "ingest timeout"
    except Exception as e:
        return False, f"ingest error: {e!s}"[:80]
    output = (r.stdout or r.stderr).strip().splitlines()
    last = output[-1][:120] if output else ""
    return r.returncode == 0, last


def is_done(text: str) -> bool:
    m = _FM_RE.match(text)
    if not m:
        return False
    s = _STATUS_RE.search(m.group(1))
    return bool(s and s.group(1).strip() == "done")


def count_trip_blocks(text: str) -> int:
    in_trips = False
    n = 0
    for line in text.splitlines():
        if line.startswith("## "):
            in_trips = line.strip() == "## Trips"
        elif in_trips and line.startswith("### "):
            n += 1
    return n


def read_last_count() -> int | None:
    try:
        return int(LAST_COUNT_FILE.read_text().strip())
    except (FileNotFoundError, ValueError):
        return None


def write_last_count(n: int) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    LAST_COUNT_FILE.write_text(str(n))


def notify(title: str, message: str) -> None:
    # AppleScript single-quotes don't escape; sanitize quotes in inputs.
    safe_title = title.replace('"', "'")
    safe_msg = message.replace('"', "'")
    script = (
        f'display notification "{safe_msg}" with title "{safe_title}" sound name "Glass"'
    )
    subprocess.run(["osascript", "-e", script], check=False, timeout=5)


def pending_digests() -> list[tuple[Path, int]]:
    out: list[tuple[Path, int]] = []
    for p in sorted(DIGEST_DIR.glob("digest-*.md")):
        text = p.read_text()
        if is_done(text):
            continue
        out.append((p, count_trip_blocks(text)))
    return out


def main() -> int:
    ok, summary = poll_gmail()
    if ok:
        try:
            STAMP_FILE.parent.mkdir(parents=True, exist_ok=True)
            STAMP_FILE.write_text(datetime.now().astimezone().isoformat() + "\n")
        except OSError:
            pass
    pending = pending_digests()
    trip_count = sum(c for _, c in pending)

    prev = read_last_count()
    if prev is not None and trip_count > prev:
        delta = trip_count - prev
        notify("Mountaineers", f"{delta} new trip(s) — {trip_count} pending triage")
    write_last_count(trip_count)

    if trip_count == 0:
        print("🏔")
    else:
        print(f"🏔 {trip_count}")
    print("---")

    if not ok:
        print(f"⚠️ ingest failed: {summary} | color=red")
        print("---")

    label = (
        f"Triage {trip_count} trip(s) in iTerm"
        if trip_count
        else "Open triage in iTerm (nothing pending)"
    )
    print(f"{label} | bash='{OPEN_TRIAGE}' terminal=false refresh=true")
    print("---")
    print(f"Last poll: {summary} | size=10")
    if pending:
        print("---")
        for p, c in pending:
            print(f"{p.stem} — {c} trip(s) | href=file://{p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
