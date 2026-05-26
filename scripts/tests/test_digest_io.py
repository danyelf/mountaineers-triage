from datetime import date


SAMPLE_BODY = """\
---
status: inbox
---

Description preamble.

## Source URLs

- https://example.invalid/x

## Trips

### 2026-05-30 — Eldorado

- **Destination:** Eldorado
- **Trip date:** Sat, May 30, 2026
- **Event URL:** https://example.invalid/eldorado
- **Status:** OPEN — 0/6 registered
- **Permission required:** Yes
- **Prerequisites:** Basic Glacier Travel Course
- **Parse:** OK

### 2026-06-13 — Longs Pass

- **Destination:** Longs Pass
- **Trip date:** Sat, Jun 13, 2026
- **Event URL:** https://example.invalid/longs
- **Parse:** OK
"""


def test_write_decision_skip_inserts_lines_without_reminder_target():
    from mountaineers.digest_io import DecisionLines, write_decision
    lines = DecisionLines(
        calendar_conflict="none",
        qualification="user reviewed",
        decision="skip",
        decision_reason="user skip",
        reminder_target=None,
        calendar_events="none (skipped — decision=skip)",
    )
    out = write_decision(SAMPLE_BODY, heading="### 2026-05-30 — Eldorado", lines=lines)
    # Lines landed in Eldorado's subsection, after **Parse:**
    assert "- **Decision:** skip — user skip" in out
    assert "- **Calendar conflict:** none" in out
    assert "- **Qualification:** user reviewed" in out
    assert "- **Calendar events:** none (skipped — decision=skip)" in out
    assert "- **Reminder target:**" not in out  # skip omits this line
    # Longs Pass left untouched
    assert out.count("- **Decision:**") == 1


def test_write_decision_pursue_includes_reminder_target():
    from mountaineers.digest_io import DecisionLines, write_decision
    lines = DecisionLines(
        calendar_conflict="09:00 AT&T training; all-day Hold for SEAF?",
        qualification="user reviewed",
        decision="pursue",
        decision_reason="user pursue",
        reminder_target=date(2026, 5, 25),
        calendar_events="evt_tag_001, evt_reg_001",
    )
    out = write_decision(SAMPLE_BODY, heading="### 2026-05-30 — Eldorado", lines=lines)
    assert "- **Decision:** pursue — user pursue" in out
    assert "- **Reminder target:** 2026-05-25" in out
    assert "- **Calendar events:** evt_tag_001, evt_reg_001" in out


def test_write_decision_targets_correct_subsection():
    from mountaineers.digest_io import DecisionLines, write_decision
    lines = DecisionLines(
        calendar_conflict="none",
        qualification="user reviewed",
        decision="wishlist",
        decision_reason="user wishlist",
        reminder_target=date(2026, 6, 1),
        calendar_events="evt_x, evt_y",
    )
    out = write_decision(SAMPLE_BODY, heading="### 2026-06-13 — Longs Pass", lines=lines)
    # Inserted under Longs Pass, NOT Eldorado
    longs_idx = out.index("### 2026-06-13 — Longs Pass")
    eldorado_idx = out.index("### 2026-05-30 — Eldorado")
    decision_idx = out.index("- **Decision:** wishlist — user wishlist")
    assert decision_idx > longs_idx
    assert decision_idx > eldorado_idx
    # No decision line under Eldorado
    eldorado_section = out[eldorado_idx:longs_idx]
    assert "- **Decision:**" not in eldorado_section


def test_write_decision_idempotent_replaces_existing_lines():
    from mountaineers.digest_io import DecisionLines, write_decision
    first = DecisionLines(
        calendar_conflict="none",
        qualification="user reviewed",
        decision="skip",
        decision_reason="user skip",
        reminder_target=None,
        calendar_events="none (skipped — decision=skip)",
    )
    out_once = write_decision(SAMPLE_BODY, heading="### 2026-05-30 — Eldorado", lines=first)
    second = DecisionLines(
        calendar_conflict="none",
        qualification="user reviewed",
        decision="pursue",
        decision_reason="user pursue",
        reminder_target=date(2026, 5, 25),
        calendar_events="evt_a, evt_b",
    )
    out_twice = write_decision(out_once, heading="### 2026-05-30 — Eldorado", lines=second)
    # Original `skip` decision was replaced, not duplicated
    assert out_twice.count("- **Decision:**") == 1
    assert "- **Decision:** pursue — user pursue" in out_twice
    assert "- **Decision:** skip" not in out_twice
    assert "- **Calendar events:** evt_a, evt_b" in out_twice
    assert out_twice.count("- **Calendar events:**") == 1


def test_write_decision_strict_idempotent_with_identical_lines():
    """Calling write_decision twice with the SAME lines should be byte-identical
    (not just count-equivalent). Catches blank-line accumulation regressions."""
    from mountaineers.digest_io import DecisionLines, write_decision
    from datetime import date
    lines = DecisionLines(
        calendar_conflict="none",
        qualification="user reviewed",
        decision="pursue",
        decision_reason="user pursue",
        reminder_target=date(2026, 5, 25),
        calendar_events="evt_a, evt_b",
    )
    once = write_decision(SAMPLE_BODY, heading="### 2026-05-30 — Eldorado", lines=lines)
    twice = write_decision(once, heading="### 2026-05-30 — Eldorado", lines=lines)
    assert once == twice, "write_decision must be byte-stable on repeated identical application"


def _digest_with_decisions(tmp_path):
    """Write a sample digest with one pursue + one skip already triaged."""
    body = """\
---
title: Test
status: triaged
completed:
digest_date: 2026-04-29
---

Test description.

## Source URLs

- https://example.invalid/a

## Trips

### 2026-05-30 — Trip A

- **Destination:** Trip A
- **Trip date:** Sat, May 30, 2026
- **Event URL:** https://example.invalid/a
- **Parse:** OK
- **Decision:** pursue — user pursue
- **Calendar events:** evt_a, evt_b

### 2026-06-13 — Trip B

- **Destination:** Trip B
- **Trip date:** Sat, Jun 13, 2026
- **Event URL:** https://example.invalid/b
- **Parse:** OK
- **Decision:** skip — user skip
- **Calendar events:** none (skipped — decision=skip)
"""
    path = tmp_path / "digest.md"
    path.write_text(body)
    return path


def test_mark_done_flips_frontmatter_and_writes_summary(tmp_path):
    from datetime import datetime, timezone
    from mountaineers.digest_io import mark_done
    path = _digest_with_decisions(tmp_path)
    mark_done(path, now=datetime(2026, 4, 29, 20, 0, tzinfo=timezone.utc))

    text = path.read_text()
    assert "status: done" in text
    assert "completed: '2026-04-29T20:00:00+00:00'" in text or "completed: 2026-04-29T20:00:00+00:00" in text
    assert "1 pursued, 1 skipped, 0 wishlisted" in text


def test_mark_done_idempotent_does_not_duplicate_summary(tmp_path):
    from datetime import datetime, timezone
    from mountaineers.digest_io import mark_done
    path = _digest_with_decisions(tmp_path)
    mark_done(path, now=datetime(2026, 4, 29, 20, 0, tzinfo=timezone.utc))
    mark_done(path, now=datetime(2026, 4, 29, 20, 5, tzinfo=timezone.utc))
    text = path.read_text()
    # Summary should only appear once even after two calls
    assert text.count("1 pursued, 1 skipped, 0 wishlisted") == 1


def test_mark_done_combo_decision_counts_as_pursued(tmp_path):
    """A 'pursue — user pursue+wishlist' decision counts as pursued in the
    mark_done summary, not wishlisted. The wishlist file is the canonical view."""
    from datetime import datetime, timezone
    from mountaineers.digest_io import mark_done
    body = """\
---
title: Test
status: triaged
digest_date: 2026-04-29
---

Test description.

## Source URLs

- https://example.invalid/a

## Trips

### 2026-05-30 — Combo Trip

- **Destination:** Combo Trip
- **Trip date:** Sat, May 30, 2026
- **Event URL:** https://example.invalid/a
- **Parse:** OK
- **Decision:** pursue — user pursue+wishlist
- **Reminder target:** 2026-05-25
- **Calendar events:** evt_a, evt_b

### 2026-06-13 — Pure Wishlist

- **Destination:** Pure Wishlist
- **Trip date:** Sat, Jun 13, 2026
- **Event URL:** https://example.invalid/b
- **Parse:** OK
- **Decision:** wishlist — user wishlist
- **Calendar events:** none (wishlisted — decision=wishlist)
"""
    path = tmp_path / "digest.md"
    path.write_text(body)
    mark_done(path, now=datetime(2026, 4, 29, 20, 0, tzinfo=timezone.utc))
    text = path.read_text()
    assert "1 pursued, 0 skipped, 1 wishlisted" in text
