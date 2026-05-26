"""Shared OAuth credentials loader for the mountaineer-events scripts.

A single `token.json` covers both Gmail (read-only) and Calendar (events).
First run after adding the Calendar scope re-prompts the user in the browser.
"""
from __future__ import annotations

import sys
from pathlib import Path

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow


SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/calendar.events",
]

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
OAUTH_CLIENT_PATH = REPO_ROOT / "gmail-oauth.json"
TOKEN_PATH = REPO_ROOT / "token.json"


def load_credentials() -> Credentials:
    """Return valid OAuth credentials, running the browser flow if needed."""
    if not OAUTH_CLIENT_PATH.exists():
        sys.exit(
            f"error: OAuth client file not found at {OAUTH_CLIENT_PATH}. "
            "Place the installed-app desktop OAuth client JSON there."
        )

    creds: Credentials | None = None
    if TOKEN_PATH.exists():
        try:
            creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)
        except Exception:
            creds = None

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            TOKEN_PATH.write_text(creds.to_json())
            return creds
        except RefreshError:
            creds = None

    if not sys.stdin.isatty():
        sys.exit(
            "error: OAuth refresh failed and stdin is not a TTY — refusing to "
            "start interactive flow (would hang under launchd). Run "
            "`uv run scripts/ingest.py` from a terminal to re-authorize."
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(OAUTH_CLIENT_PATH), SCOPES)
    new_creds = flow.run_local_server(port=0)
    # google_auth_oauthlib.flow.run_local_server is typed as
    # `Credentials | external_account_authorized_user.Credentials` for generality,
    # but the installed-app desktop flow only ever produces the OAuth2 variant.
    assert isinstance(new_creds, Credentials), (
        f"unexpected credentials type from installed-app flow: {type(new_creds).__name__}"
    )
    TOKEN_PATH.write_text(new_creds.to_json())
    return new_creds
