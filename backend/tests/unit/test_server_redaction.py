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
