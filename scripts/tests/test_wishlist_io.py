"""Tests for mountaineers.wishlist_io — file I/O for the wishlist collection."""
from __future__ import annotations

import pytest


def test_creates_file_when_missing(tmp_path):
    from mountaineers.wishlist_io import append_to_wishlist
    path = tmp_path / "_wishlist.md"
    assert not path.exists()
    append_to_wishlist(path, "Mt. Si via Old Si Trail", "https://example.invalid/si")
    text = path.read_text()
    assert text.startswith("# Wishlist\n")
    assert "Trips I'd like to do sometime" in text
    assert "| Destination | Trip URL |" in text
    assert "|-------------|----------|" in text
    assert "| Mt. Si via Old Si Trail | https://example.invalid/si |" in text
    # File ends with a newline
    assert text.endswith("\n")


def test_appends_to_existing_file(tmp_path):
    from mountaineers.wishlist_io import append_to_wishlist
    path = tmp_path / "_wishlist.md"
    append_to_wishlist(path, "First Trip", "https://example.invalid/first")
    append_to_wishlist(path, "Second Trip", "https://example.invalid/second")
    text = path.read_text()
    # Header appears exactly once
    assert text.count("# Wishlist") == 1
    assert text.count("| Destination | Trip URL |") == 1
    # Both rows present, in append order
    first_idx = text.index("| First Trip | https://example.invalid/first |")
    second_idx = text.index("| Second Trip | https://example.invalid/second |")
    assert first_idx < second_idx


def test_rejects_empty_destination(tmp_path):
    from mountaineers.wishlist_io import append_to_wishlist
    path = tmp_path / "_wishlist.md"
    with pytest.raises(ValueError):
        append_to_wishlist(path, "", "https://example.invalid/x")
    # File should NOT have been created on the failing call
    assert not path.exists()


def test_rejects_empty_url(tmp_path):
    from mountaineers.wishlist_io import append_to_wishlist
    path = tmp_path / "_wishlist.md"
    with pytest.raises(ValueError):
        append_to_wishlist(path, "Some Destination", "")
    assert not path.exists()
