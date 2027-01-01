"""httpx request URLs carry storage paths and query values: never log them at INFO."""

from __future__ import annotations

import logging

from app.logging import configure_logging


def test_http_client_urls_are_not_logged_at_info() -> None:
    configure_logging()
    assert not logging.getLogger("httpx").isEnabledFor(logging.INFO)
    assert not logging.getLogger("httpcore").isEnabledFor(logging.INFO)
