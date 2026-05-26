"""File I/O for the wishlist collection.

The wishlist file lives at WORKFLOW_DIR / "_wishlist.md". It accumulates
trips the user wants to do someday (possibly on their own). Pure I/O,
no calendar / no network. Mirrors the shape of digest_io.py.
"""
from __future__ import annotations

from pathlib import Path

WISHLIST_HEADER = """# Wishlist

Trips I'd like to do sometime, possibly on my own. Sourced from Mountaineers triage decisions.

| Destination | Trip URL |
|-------------|----------|
"""


def append_to_wishlist(path: Path, destination: str, event_url: str) -> None:
    """Append a row to the wishlist file, creating it with the header if absent.

    Raises ValueError if destination or event_url is empty.
    """
    if not destination:
        raise ValueError("destination must be non-empty")
    if not event_url:
        raise ValueError("event_url must be non-empty")
    row = f"| {destination} | {event_url} |\n"
    if not path.exists():
        path.write_text(WISHLIST_HEADER + row)
        return
    with path.open("a") as f:
        f.write(row)
