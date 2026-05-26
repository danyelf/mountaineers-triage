#!/usr/bin/env python3
"""Gmail -> digest ingest helper.

Pulls Mountaineers per-trip notifications — each trip arrives in its own
message with a subject matching ``^New Mountaineers .+ Added$``. Gmail often
groups related trip notifications into a single thread, so the ingest queries
``users().messages().list`` (not threads) to address every message
individually. Dedup is by trip URL: any URL already captured by an existing
digest is skipped, so re-running with a wide window is cheap. The result is
one digest tagged with ``gmail_message_ids``.

Usage:
    uv run scripts/ingest.py [--since 14d]
"""

from __future__ import annotations

import argparse
import base64
import email.utils
import re
import sys
from datetime import datetime
from pathlib import Path

import requests
from googleapiclient.discovery import build
from mountaineers.auth import load_credentials
from mountaineers.config import load_config
from mountaineers.entity import render_trips_section
from mountaineers.event_parser import ParsedTrip, parse_event_page


LOCAL_TZ = load_config().local_tz

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW_DIR = REPO_ROOT / "docs" / "mountaineers-trips"
ARCHIVE_DIR = WORKFLOW_DIR / "_archive"

ACTIVITY_URL_RE = re.compile(
    r"""<a\b[^>]*\bhref\s*=\s*["']([^"']*mountaineers\.org/[^"']+)["'][^>]*>(.*?)</a>""",
    re.IGNORECASE | re.DOTALL,
)
TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")

# Mountaineers digest emails include exactly one non-trip anchor per message
# — a footer "edit your preferences" link pointing at /edit-profile. Other
# account/auth paths have been seen in adjacent Mountaineers emails. Filter
# them out by path prefix so real trip URLs (which live under /activities/,
# /locations-lodges/, /about/.../seminars-clinics/, etc.) all pass through.
NON_TRIP_URL_PREFIXES = (
    "/edit-profile",
    "/account",
    "/accounts",
    "/notifications",
    "/login",
    "/logout",
)

HTTP_USER_AGENT = "mountaineer-events/1.0"

# Per-trip notifications. Subject example: "New Mountaineers Climbing Trip Added"
NEW_TRIP_SUBJECT_RE = re.compile(r"^New Mountaineers .+ Added$")


def walk_parts(payload: dict):
    """Yield every MIME part in a message payload, depth-first."""
    yield payload
    for part in payload.get("parts", []) or []:
        yield from walk_parts(part)


def decode_body(part: dict) -> str:
    data = part.get("body", {}).get("data")
    if not data:
        return ""
    raw = base64.urlsafe_b64decode(data.encode("ascii"))
    # Gmail bodies are UTF-8 in practice; be lenient.
    return raw.decode("utf-8", errors="replace")


def extract_html_and_text(payload: dict) -> tuple[str, str]:
    html = ""
    text = ""
    for part in walk_parts(payload):
        mime = part.get("mimeType", "")
        if mime == "text/html" and not html:
            html = decode_body(part)
        elif mime == "text/plain" and not text:
            text = decode_body(part)
    return html, text


def _href_path(href: str) -> str:
    """Return the path portion of a mountaineers.org URL (from the first '/'
    after the host, lowercased) for prefix matching."""
    lower = href.lower()
    idx = lower.find("mountaineers.org")
    if idx == -1:
        return lower
    return lower[idx + len("mountaineers.org"):]


def extract_activity_urls(html: str) -> list[tuple[str, str]]:
    """Return (href, anchor_text) pairs in document order, deduplicated by href.

    Filters out known non-trip paths (account/footer links) so the real trip
    anchors — which span several path patterns (/activities/, /locations-lodges/,
    /about/.../seminars-clinics/, …) — can all pass through on a broad regex.
    """
    seen: set[str] = set()
    results: list[tuple[str, str]] = []
    for match in ACTIVITY_URL_RE.finditer(html):
        href = match.group(1).strip()
        path = _href_path(href)
        if any(path.startswith(p) for p in NON_TRIP_URL_PREFIXES):
            continue
        anchor = match.group(2)
        anchor_text = WS_RE.sub(" ", TAG_RE.sub(" ", anchor)).strip()
        if href in seen:
            continue
        seen.add(href)
        results.append((href, anchor_text))
    return results


def fetch_and_parse_trips(urls: list[tuple[str, str]]) -> list[ParsedTrip]:
    """Fetch each URL and return the corresponding ParsedTrip list.

    Sequential — typical digest is small. Failures (HTTP error, ParseError)
    produce a stub ParsedTrip with appropriate `missing_fields` so the entity
    still records the URL and the user sees what's missing at triage.
    """
    out: list[ParsedTrip] = []
    for href, _ in urls:
        try:
            resp = requests.get(href, headers={"User-Agent": HTTP_USER_AGENT}, timeout=30)
            resp.raise_for_status()
        except requests.RequestException as exc:
            stub = ParsedTrip(event_url=href)
            stub.missing_fields = [f"http_error:{exc.__class__.__name__}"]
            out.append(stub)
            continue
        result = parse_event_page(resp.text, href)
        if not isinstance(result, ParsedTrip):
            stub = ParsedTrip(event_url=href)
            stub.missing_fields = [f"parse_error:{result.reason}"]
            out.append(stub)
            continue
        out.append(result)
    return out


def get_header(payload: dict, name: str) -> str:
    for h in payload.get("headers", []) or []:
        if h.get("name", "").lower() == name.lower():
            return h.get("value", "")
    return ""


# ---------------------------------------------------------------------------
# Per-trip ingest
# ---------------------------------------------------------------------------


KNOWN_URL_RE = re.compile(
    r"https?://(?:www\.)?mountaineers\.org/[^\s)>'\"]+",
    re.IGNORECASE,
)


def collect_known_trip_urls() -> set[str]:
    """Scan every entity markdown (active + archived) for mountaineers.org URLs.

    URLs in the ``## Source URLs`` and ``**Event URL:**`` sections are the
    authoritative record of what's been ingested. Used to dedup new candidate
    messages without any Gmail-side state.
    """
    known: set[str] = set()
    search_dirs: list[Path] = []
    if WORKFLOW_DIR.exists():
        search_dirs.append(WORKFLOW_DIR)
    if ARCHIVE_DIR.exists():
        search_dirs.append(ARCHIVE_DIR)
    for directory in search_dirs:
        for md in directory.glob("*.md"):
            if md.name.lower() == "readme.md":
                continue
            text = md.read_text()
            for match in KNOWN_URL_RE.finditer(text):
                known.add(match.group(0).rstrip(".,);:"))
    return known


def _message_date(message: dict) -> datetime:
    """Return the parsed Date of a Gmail message; oldest sorts first.

    Falls back to epoch-0 if the Date header is missing or unparseable so the
    message doesn't silently drop out of the sort.
    """
    payload = message.get("payload", {})
    date_header = get_header(payload, "Date")
    if not date_header:
        return datetime.fromtimestamp(0, tz=LOCAL_TZ)
    dt = email.utils.parsedate_to_datetime(date_header)
    if dt is None:
        return datetime.fromtimestamp(0, tz=LOCAL_TZ)
    return dt


def fetch_new_trip_messages(service, *, since: str) -> list[dict]:
    """Return full Gmail messages whose subject matches the new-trip regex.

    Queries ``users().messages().list`` directly so multi-message threads
    don't drop their tail. Re-checks the subject regex per message because
    Gmail's ``subject:`` operator is word-level, not anchored.
    """
    query = f"newer_than:{since} {load_config().gmail_subject_query}"
    messages: list[dict] = []
    page_token: str | None = None
    while True:
        resp = (
            service.users()
            .messages()
            .list(userId="me", q=query, maxResults=100, pageToken=page_token)
            .execute()
        )
        for stub in resp.get("messages", []):
            full = (
                service.users()
                .messages()
                .get(userId="me", id=stub["id"], format="full")
                .execute()
            )
            subject = get_header(full.get("payload", {}), "Subject").strip()
            if not NEW_TRIP_SUBJECT_RE.match(subject):
                continue
            messages.append(full)
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    messages.sort(key=_message_date)
    return messages


def render_new_format_entity(
    *,
    now_pt: datetime,
    message_ids: list[str],
    urls: list[tuple[str, str]],
    trips: list[ParsedTrip],
) -> str:
    digest_date = now_pt.strftime("%Y-%m-%d")
    title_time = now_pt.strftime("%Y-%m-%d %H:%M PT")

    if urls:
        url_lines = "\n".join(
            f"- {anchor or '(no anchor text)'}: {href}" for href, anchor in urls
        )
    else:
        url_lines = "(none extracted — user paste required)"

    trips_block = render_trips_section(trips) if trips else "## Trips\n\n(no URLs to parse)\n"

    message_id_lines = "\n".join(f"  - {mid}" for mid in message_ids)

    body = f"""---
title: Digest {title_time}
status: inbox
source: Gmail subject:"New Mountaineers ... Added"
completed:
digest_date: {digest_date}
gmail_message_ids:
{message_id_lines}
---

Batched Mountaineers new-trip notifications ingested {title_time}. {len(message_ids)} message(s).

## Source URLs

{url_lines}

{trips_block}"""
    return body


def run_ingest_new(service, *, since: str) -> int:
    """Fetch un-ingested per-trip notifications and write a digest."""
    candidates = fetch_new_trip_messages(service, since=since)
    if not candidates:
        print("no new messages to ingest")
        return 0

    known_urls = collect_known_trip_urls()

    seen_urls: set[str] = set()
    all_urls: list[tuple[str, str]] = []
    fresh_message_ids: list[str] = []
    skipped_dupes = 0

    for message in candidates:
        mid = message["id"]
        payload = message.get("payload", {})
        subject = get_header(payload, "Subject").strip() or "(no subject)"
        html, _ = extract_html_and_text(payload)
        message_urls = extract_activity_urls(html) if html else []

        # Every URL in this message has already been captured by another
        # entity — treat as a delayed duplicate and skip it.
        if message_urls and all(href in known_urls for href, _ in message_urls):
            skipped_dupes += 1
            continue

        added_any = False
        for href, anchor in message_urls:
            if href in seen_urls or href in known_urls:
                continue
            seen_urls.add(href)
            all_urls.append((href, anchor))
            added_any = True

        if added_any or not message_urls:
            fresh_message_ids.append(mid)
            if not message_urls:
                print(
                    f"warning: no trip URL extracted from message {mid} "
                    f"(subject: {subject!r})",
                    file=sys.stderr,
                )

    if not fresh_message_ids:
        if skipped_dupes:
            print(
                f"no new messages to ingest "
                f"({skipped_dupes} duplicate(s) of known URLs)"
            )
        else:
            print("no new messages to ingest")
        return 0

    now_pt = datetime.now(LOCAL_TZ)
    slug = f"digest-{now_pt.strftime('%Y-%m-%d-%H%M')}"
    target = WORKFLOW_DIR / f"{slug}.md"

    if target.exists():
        sys.exit(f"error: refusing to overwrite existing entity {target}")

    parsed_trips = fetch_and_parse_trips(all_urls)
    body = render_new_format_entity(
        now_pt=now_pt,
        message_ids=fresh_message_ids,
        urls=all_urls,
        trips=parsed_trips,
    )
    target.write_text(body)

    print(f"wrote: {target}")
    print(f"messages bundled: {len(fresh_message_ids)}")
    if skipped_dupes:
        print(f"messages skipped as duplicates of known URLs: {skipped_dupes}")
    print(f"urls extracted: {len(all_urls)}")
    print(f"digest_date: {now_pt.strftime('%Y-%m-%d')}")
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Pull new Mountaineers trip notifications from Gmail and write a "
            "digest into docs/mountaineers-trips for triage."
        )
    )
    parser.add_argument(
        "--since",
        default="14d",
        help=(
            "How far back to search Gmail, as newer_than:<value>. Default: "
            "14d. Already-ingested trips are skipped, so a wide window is cheap."
        ),
    )
    # Accepted for backward compatibility (e.g. the SwiftBar plugin). Ingesting
    # new per-trip notifications is now the only mode, so this is a no-op.
    parser.add_argument("--ingest-new", action="store_true", help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    creds = load_credentials()
    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    return run_ingest_new(service, since=args.since)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
