"""Log lines must not carry phone numbers, query strings or signed links."""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Iterator
from typing import Any

import pytest
from app.core.sentry import MAX_TEXT_LEN
from app.logging import JsonFormatter, configure_logging
from app.main import create_app
from app.routers import telemetry_frontend_errors
from fastapi.testclient import TestClient

PHONE = "+260977123456"


@pytest.fixture
def restore_logging() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    names = ("httpx", "httpcore", "uvicorn.access")
    levels = {name: logging.getLogger(name).level for name in names}
    yield
    root.handlers[:] = handlers
    root.setLevel(level)
    for name, value in levels.items():
        logging.getLogger(name).setLevel(value)


def _format(message: str, *args: Any, exc_info: Any = None) -> dict[str, Any]:
    record = logging.LogRecord("t", logging.WARNING, __file__, 1, message, args, exc_info)
    parsed = json.loads(JsonFormatter().format(record))
    assert isinstance(parsed, dict)
    return parsed


def test_url_loggers_are_quiet(restore_logging: None) -> None:
    configure_logging()
    logging.getLogger().setLevel(logging.INFO)  # what production runs at
    for name in ("httpx", "httpcore", "httpcore.http11", "uvicorn.access"):
        assert not logging.getLogger(name).isEnabledFor(logging.INFO), name
        assert logging.getLogger(name).isEnabledFor(logging.WARNING), name
    assert logging.getLogger("app.middleware").isEnabledFor(logging.INFO)


def test_message_is_scrubbed() -> None:
    line = _format("lookup failed %s for %s", "https://db.invalid/rest?phone=eq.1", PHONE)
    assert line["message"] == (
        "lookup failed https://db.invalid/rest?[redacted-query] for [redacted-phone]"
    )


def test_access_line_loses_its_query() -> None:
    line = _format('%s - "%s %s HTTP/%s" %d', "1.1.1.1:1", "GET", "/x?token=canary", "1.1", 200)
    assert "canary" not in line["message"]
    assert "GET /x?[redacted-query]" in line["message"]


def test_database_row_spanning_lines_is_masked_in_a_traceback() -> None:
    try:
        raise ValueError("bad\nDETAIL:  Failing row contains (1, Road\nnext to canary, x).")
    except ValueError:
        line = _format("failed", exc_info=sys.exc_info())
    assert "canary" not in line["exc_info"]


def test_traceback_is_scrubbed_and_keeps_its_last_line() -> None:
    try:
        raise ValueError(f"row for {PHONE}\n" + "x\n" * MAX_TEXT_LEN + "final line")
    except ValueError:
        line = _format("failed", exc_info=sys.exc_info())
    assert PHONE not in line["exc_info"]
    assert "[redacted-phone]" in line["exc_info"]
    assert line["exc_info"].endswith("final line")


def test_browser_error_url_is_logged_without_query(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(telemetry_frontend_errors, "bump_rate_counter", lambda **_kwargs: (True, 0))
    client = TestClient(create_app())
    # create_app() replaces the root handlers, so listen on the module logger itself.
    telemetry_frontend_errors.logger.addHandler(caplog.handler)
    with caplog.at_level("ERROR", logger=telemetry_frontend_errors.logger.name):
        response = client.post(
            "/telemetry/frontend-errors",
            json={"message": "boom", "url": "https://shop.invalid/en/x?code=canary#t=canary"},
        )
    telemetry_frontend_errors.logger.removeHandler(caplog.handler)
    assert response.status_code == 200
    records = [r for r in caplog.records if r.name == telemetry_frontend_errors.logger.name]
    assert len(records) == 1
    assert "canary" not in str(records[0].__dict__)
    assert "https://shop.invalid/en/x" in records[0].getMessage()
