"""User-editable configuration loader.

Values come from `config.toml` at the repo root (gitignored). On first run,
copy `config.example.toml` to `config.toml` and edit. See SETUP.md.
"""
from __future__ import annotations

import sys
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CONFIG_PATH = REPO_ROOT / "config.toml"
EXAMPLE_PATH = REPO_ROOT / "config.example.toml"


@dataclass(frozen=True)
class Config:
    local_tz: ZoneInfo
    secondary_read_calendars: tuple[str, ...]
    gmail_subject_query: str


def _die(msg: str) -> "Config":
    sys.exit(f"error: {msg}")


@lru_cache(maxsize=1)
def load_config() -> Config:
    if not CONFIG_PATH.exists():
        return _die(
            f"config file not found at {CONFIG_PATH}. "
            f"Copy {EXAMPLE_PATH.name} to {CONFIG_PATH.name} and edit (see SETUP.md)."
        )

    with CONFIG_PATH.open("rb") as f:
        data = tomllib.load(f)

    tz_name = data.get("local_tz")
    if not isinstance(tz_name, str):
        return _die(f"{CONFIG_PATH}: 'local_tz' must be a string IANA zone name")
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return _die(f"{CONFIG_PATH}: unknown timezone {tz_name!r}")

    secondaries = data.get("secondary_read_calendars", [])
    if not isinstance(secondaries, list) or not all(isinstance(s, str) for s in secondaries):
        return _die(f"{CONFIG_PATH}: 'secondary_read_calendars' must be a list of strings")

    query = data.get("gmail_subject_query")
    if not isinstance(query, str) or not query.strip():
        return _die(f"{CONFIG_PATH}: 'gmail_subject_query' must be a non-empty string")

    return Config(
        local_tz=tz,
        secondary_read_calendars=tuple(secondaries),
        gmail_subject_query=query,
    )
