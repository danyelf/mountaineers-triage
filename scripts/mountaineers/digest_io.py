"""Digest read/write helpers for the triage TUI.

File I/O only — no network, no calendar. Round-trip preservation is the
contract: write_decision and mark_done modify a digest in-place without
disturbing unrelated content.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

import yaml

from mountaineers.entity import parse_entity_trips


_TRIAGE_FIELD_LABELS = (
    "Calendar conflict",
    "Qualification",
    "Decision",
    "Reminder target",
    "Calendar events",
)


@dataclass
class DecisionLines:
    calendar_conflict: str
    qualification: str
    decision: str                    # "pursue" | "skip" | "wishlist"
    decision_reason: str
    reminder_target: Optional[date]   # None on skip
    calendar_events: str


def _is_triage_field_line(line: str) -> bool:
    if not line.startswith("- **"):
        return False
    return any(line.startswith(f"- **{label}:**") for label in _TRIAGE_FIELD_LABELS)


def _render_decision_lines(lines: DecisionLines) -> str:
    parts = [
        f"- **Calendar conflict:** {lines.calendar_conflict}",
        f"- **Qualification:** {lines.qualification}",
        f"- **Decision:** {lines.decision} — {lines.decision_reason}",
    ]
    if lines.reminder_target is not None:
        parts.append(f"- **Reminder target:** {lines.reminder_target.isoformat()}")
    parts.append(f"- **Calendar events:** {lines.calendar_events}")
    return "\n".join(parts)


def write_decision(body: str, *, heading: str, lines: DecisionLines) -> str:
    """Splice the four/five `**...:**` decision lines into the trip subsection
    identified by `heading`. Heading-anchored, idempotent (replaces existing
    triage-field lines if present).

    The new lines land immediately after the subsection's `- **Parse:**` line.
    Any prior triage-field lines (Calendar conflict / Qualification / Decision /
    Reminder target / Calendar events) are removed before the new block is
    inserted, so re-running write_decision on a previously-triaged subsection
    replaces rather than duplicates.
    """
    rendered = _render_decision_lines(lines)
    rendered_lines = rendered.splitlines()
    src = body.splitlines(keepends=False)
    out: list[str] = []
    in_target = False
    inserted = False
    target_marker = heading.strip()

    for ln in src:
        # Entering target subsection
        if not in_target and ln.strip() == target_marker:
            in_target = True
            out.append(ln)
            continue

        # Leaving target subsection — next subsection or new top-level section
        if in_target and (ln.startswith("### ") or ln.startswith("## ")):
            if not inserted:
                if out and out[-1] != "":
                    out.append("")
                out.extend(rendered_lines)
                out.append("")
                inserted = True
            in_target = False
            out.append(ln)
            continue

        # Within target subsection: drop any pre-existing triage-field line
        if in_target and _is_triage_field_line(ln):
            continue

        # Within target subsection, after rendered block has been inserted:
        # absorb stray blank lines so re-running does not accumulate extras.
        if in_target and inserted and ln == "":
            continue

        # Within target subsection: insert AFTER the **Parse:** line
        if in_target and ln.startswith("- **Parse:**") and not inserted:
            out.append(ln)
            out.append("")
            out.extend(rendered_lines)
            inserted = True
            continue

        out.append(ln)

    # Target was the last subsection in the body, no trailing boundary line found
    if in_target and not inserted:
        if out and out[-1] != "":
            out.append("")
        out.extend(rendered_lines)

    return "\n".join(out) + ("\n" if body.endswith("\n") else "")


_FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)


def mark_done(path: Path, *, now: Optional[datetime] = None) -> None:
    """Flip frontmatter to done, set completed, prepend a body summary.

    Idempotent: a second call updates the timestamp but does not duplicate
    the summary line.
    """
    if now is None:
        now = datetime.now(timezone.utc)
    text = path.read_text()
    match = _FRONTMATTER_RE.match(text)
    if not match:
        raise ValueError(f"{path}: missing YAML frontmatter")
    fm = yaml.safe_load(match.group(1)) or {}
    fm["status"] = "done"
    fm["completed"] = now.isoformat()
    body = text[match.end():]

    blocks = parse_entity_trips(body)
    pursued = sum(1 for b in blocks if b.decision_kind == "pursue")
    skipped = sum(1 for b in blocks if b.decision_kind == "skip")
    wishlisted = sum(1 for b in blocks if b.decision_kind == "wishlist")
    summary = f"{pursued} pursued, {skipped} skipped, {wishlisted} wishlisted"

    body_lines = body.splitlines(keepends=False)
    head_window = body_lines[:5]
    if not any(line.strip() == summary for line in head_window):
        body = summary + "\n\n" + body

    new_fm = yaml.safe_dump(fm, sort_keys=False).rstrip()
    path.write_text(f"---\n{new_fm}\n---\n{body}")
