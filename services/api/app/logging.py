from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from app.core.sentry import scrub_lines
from app.settings import get_settings

# These log every request URL at INFO, and database filters and signed links live in the
# query string. ``api_request_completed`` already records method, path, status and duration.
_QUIET_LOGGERS = ("httpx", "httpcore", "uvicorn.access")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "message": scrub_lines(record.getMessage()),
            "logger": record.name,
        }

        request_id = getattr(record, "request_id", None)
        if request_id:
            payload["request_id"] = request_id

        path = getattr(record, "path", None)
        if path:
            payload["path"] = path

        # These are explicitly enumerated to keep logs structured while never
        # serialising arbitrary ``extra`` data (which may contain a payload, URL,
        # credentials, or PII). They are all low-cardinality operational fields.
        for field in (
            "dependency",
            "failure_kind",
            "method",
            "status_code",
            "duration_ms",
            "vendor_id",
            "rail",
            # Outbox lines: the event type and a hash of the entity, never the key.
            "dedupe_event_type",
            "dedupe_entity_hash",
            "error_type",
        ):
            value = getattr(record, field, None)
            if isinstance(value, (str, int, float)):
                payload[field] = value

        alert = getattr(record, "alert", None)
        if isinstance(alert, str):
            payload["alert"] = alert

        event_id = getattr(record, "event_id", None)
        if isinstance(event_id, str):
            payload["event_id"] = event_id

        flags = getattr(record, "flags", None)
        if isinstance(flags, list) and all(isinstance(item, str) for item in flags):
            payload["flags"] = flags

        exception_type = getattr(record, "exception_type", None)
        if isinstance(exception_type, str):
            payload["exception_type"] = exception_type
        exception_frames = getattr(record, "exception_frames", None)
        if isinstance(exception_frames, list) and all(
            isinstance(frame, str) for frame in exception_frames
        ):
            payload["exception_frames"] = exception_frames

        if record.exc_info:
            payload["exc_info"] = scrub_lines(self.formatException(record.exc_info))

        return json.dumps(payload, ensure_ascii=True)


def error_fields() -> dict[str, str]:
    """``extra`` for a log line inside ``except``: the error's type, never its text.

    A database or HTTP error can quote a whole row, phone number and message included.
    """
    return {"error_type": type(sys.exception()).__name__}


def configure_logging() -> None:
    settings = get_settings()
    root = logging.getLogger()
    root.handlers.clear()

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(settings.log_level.upper())

    # httpx logs every request URL at INFO. Storage and database calls put file
    # paths and filter values in those URLs, so keep them out of the logs.
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(logger_name).handlers.clear()
        logging.getLogger(logger_name).propagate = True

    for logger_name in _QUIET_LOGGERS:
        logging.getLogger(logger_name).setLevel(logging.WARNING)


def log_with_request(
    logger: logging.Logger,
    level: int,
    message: str,
    *,
    request_id: str | None = None,
    path: str | None = None,
) -> None:
    extra: dict[str, str] = {}
    if request_id:
        extra["request_id"] = request_id
    if path:
        extra["path"] = path
    logger.log(level, message, extra=extra)
