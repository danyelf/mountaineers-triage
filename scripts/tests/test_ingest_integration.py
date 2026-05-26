"""Smoke tests for ingest.py's fetch-and-parse step.

These don't talk to Gmail — they exercise `fetch_and_parse_trips` against a
single fixture URL using monkeypatched requests.get.
"""
from datetime import date
from pathlib import Path

import pytest

from mountaineers.event_parser import ParsedTrip


def test_fetch_and_parse_trips_uses_parser(monkeypatch):
    import ingest  # scripts/ingest.py

    fixture = Path(__file__).parent / "fixtures" / "event_pages" / "thornton.html"

    class FakeResp:
        text = fixture.read_text()
        def raise_for_status(self): pass

    captured: list[str] = []
    def fake_get(url, **kwargs):
        captured.append(url)
        return FakeResp()

    monkeypatch.setattr(ingest.requests, "get", fake_get)

    urls = [("https://example.invalid/thornton", "Thornton Lakes")]
    result = ingest.fetch_and_parse_trips(urls)
    assert len(result) == 1
    trip = result[0]
    assert isinstance(trip, ParsedTrip)
    assert trip.destination == "Thornton Lakes & Trappers Peak"
    assert trip.trip_date_start == date(2026, 5, 2)
    assert captured == ["https://example.invalid/thornton"]


def test_fetch_and_parse_trips_handles_http_error(monkeypatch):
    import ingest

    import requests as _requests
    def fake_get(url, **kwargs):
        raise _requests.exceptions.ConnectionError("boom")

    monkeypatch.setattr(ingest.requests, "get", fake_get)

    result = ingest.fetch_and_parse_trips([("https://example.invalid/x", "x")])
    assert len(result) == 1
    assert result[0].destination is None
    assert any("http_error" in m for m in result[0].missing_fields)
