"""Auth module smoke tests — no live OAuth flow."""
from mountaineers import auth


def test_scopes_include_gmail_and_calendar():
    assert any("gmail" in s for s in auth.SCOPES)
    assert any("calendar" in s for s in auth.SCOPES)


def test_paths_are_under_repo_root():
    assert auth.OAUTH_CLIENT_PATH.name == "gmail-oauth.json"
    assert auth.TOKEN_PATH.name == "token.json"
    # Both should resolve under the same parent dir.
    assert auth.OAUTH_CLIENT_PATH.parent == auth.TOKEN_PATH.parent
