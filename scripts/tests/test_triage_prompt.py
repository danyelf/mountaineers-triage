"""Tests for triage.prompt_decision keystroke mapping."""
from __future__ import annotations

import io

from rich.console import Console


def _silent_console() -> Console:
    return Console(file=io.StringIO())


def test_lowercase_p_returns_pursue(monkeypatch):
    from triage import prompt_decision
    monkeypatch.setattr("builtins.input", lambda: "p")
    assert prompt_decision(_silent_console()) == "pursue"


def test_capital_P_returns_pursue_plus_wishlist(monkeypatch):
    from triage import prompt_decision
    monkeypatch.setattr("builtins.input", lambda: "P")
    assert prompt_decision(_silent_console()) == "pursue+wishlist"


def test_lowercase_w_returns_wishlist(monkeypatch):
    from triage import prompt_decision
    monkeypatch.setattr("builtins.input", lambda: "w")
    assert prompt_decision(_silent_console()) == "wishlist"


def test_lowercase_s_returns_skip(monkeypatch):
    from triage import prompt_decision
    monkeypatch.setattr("builtins.input", lambda: "s")
    assert prompt_decision(_silent_console()) == "skip"


def test_lowercase_q_returns_quit(monkeypatch):
    from triage import prompt_decision
    monkeypatch.setattr("builtins.input", lambda: "q")
    assert prompt_decision(_silent_console()) == "quit"


def test_eof_returns_quit(monkeypatch):
    from triage import prompt_decision

    def raise_eof():
        raise EOFError

    monkeypatch.setattr("builtins.input", raise_eof)
    assert prompt_decision(_silent_console()) == "quit"


def test_invalid_then_valid_retries(monkeypatch):
    from triage import prompt_decision
    inputs = iter(["x", "p"])
    monkeypatch.setattr("builtins.input", lambda: next(inputs))
    assert prompt_decision(_silent_console()) == "pursue"
