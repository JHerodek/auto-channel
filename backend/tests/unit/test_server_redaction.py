import logging

from autochannel.api.security import OAUTH_CALLBACK_PATH
from autochannel.server import RedactOAuthQuery


def _record(path: str) -> logging.LogRecord:
    return logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", "GET", path, "1.1", 302),
        None,
    )


def test_callback_query_is_removed_from_access_log() -> None:
    record = _record(f"{OAUTH_CALLBACK_PATH}?code=SECRET&state=SECRET2")
    assert RedactOAuthQuery().filter(record) is True
    assert record.getMessage().endswith('"GET /api/v1/oauth/youtube/callback HTTP/1.1" 302')
    assert "SECRET" not in record.getMessage()


def test_other_paths_are_untouched() -> None:
    record = _record("/api/v1/projects?limit=5")
    RedactOAuthQuery().filter(record)
    assert "limit=5" in record.getMessage()


def test_relay_callback_query_is_removed_from_access_log() -> None:
    # F5-T03: o callback genérico (TikTok, Instagram, Facebook, X) também tira code e state do log.
    record = _record("/api/v1/oauth/tiktok/callback?code=SECRET&state=49213.SECRET2")
    RedactOAuthQuery().filter(record)
    assert record.getMessage().endswith('"GET /api/v1/oauth/tiktok/callback HTTP/1.1" 302')
    assert "SECRET" not in record.getMessage()


def test_unknown_platform_callback_is_not_treated_as_oauth() -> None:
    record = _record("/api/v1/oauth/evil/callback?code=keep")
    RedactOAuthQuery().filter(record)
    assert "code=keep" in record.getMessage()
