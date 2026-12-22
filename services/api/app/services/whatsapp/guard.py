"""Gate every inbound vendor message passes before a command is read.

STOP and START are handled by the webhook before this, so an old STOP still works.
Every check fails closed.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.ratelimit import bump_rate_counter
from app.services.whatsapp.bindings import resolve_bound_vendor
from app.services.whatsapp.phones import e164

logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(minutes=10)
_CLOCK_SKEW = timedelta(minutes=5)
RATE_SCOPE = "whatsapp_vendor_inbound"
RATE_LIMIT = 30
RATE_WINDOW = timedelta(minutes=10)


def is_stale(message: dict[str, Any], *, now: datetime | None = None) -> bool:
    """True when Meta's send time is missing, unreadable, too old or in the future."""
    try:
        sent_at = datetime.fromtimestamp(int(str(message.get("timestamp"))), tz=UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        return True
    age = (now or datetime.now(UTC)) - sent_at
    return age > STALE_AFTER or age < -_CLOCK_SKEW


def within_rate_limit(client: Any, phone: str) -> bool:
    """Count this message against the sender. An unreadable counter means no."""
    number = e164(phone)
    if number is None:
        return False
    try:
        allowed, _retry_after = bump_rate_counter(
            scope=RATE_SCOPE,
            key=number,
            window=RATE_WINDOW,
            limit=RATE_LIMIT,
            client=client,
        )
    except Exception as exc:
        logger.warning(
            "whatsapp.vendor_rate_check_failed", extra={"error_type": type(exc).__name__}
        )
        return False
    return allowed


def admit_vendor_message(
    client: Any,
    *,
    phone: str,
    message: dict[str, Any],
    now: datetime | None = None,
) -> dict[str, str] | None:
    """The bound vendor for a fresh, within-limit message, else None."""
    if is_stale(message, now=now):
        logger.info("whatsapp.vendor_message_stale")
        return None
    if not within_rate_limit(client, phone):
        logger.info("whatsapp.vendor_message_rate_limited")
        return None
    return resolve_bound_vendor(client, phone)
