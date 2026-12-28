"""The error log line that asks staff to look at a parked delivered message.

Sentry emails on a new issue only, and groups a log line by its fixed wording, so without a
fingerprint only the first order ever would be emailed. Each order gets its own issue, up to
a daily limit; the orders after that share one issue for the day, so a long outage cannot
flood the inbox. The limit is counted in each server process and starts again on a restart.
"""

from __future__ import annotations

import logging
from datetime import date

import sentry_sdk

DELIVERED_MESSAGE_ALERT = "delivered_message_needs_staff"
ORDERS_EMAILED_PER_DAY = 5

_day: date | None = None
_orders: set[str] = set()


def fingerprint(order_id: str, today: date) -> list[str]:
    global _day
    # Only forwards: a batch that began before midnight must not restart the count.
    if _day is None or today > _day:
        _day = today
        _orders.clear()
    if order_id in _orders or len(_orders) < ORDERS_EMAILED_PER_DAY:
        _orders.add(order_id)
        return [DELIVERED_MESSAGE_ALERT, order_id]
    return [DELIVERED_MESSAGE_ALERT, "more-orders", today.isoformat()]


def alert_staff(
    log: logging.Logger, message: str, *args: object, order_id: str, today: date
) -> None:
    """``message`` names the order with its last ``%s``."""
    with sentry_sdk.new_scope() as scope:
        scope.fingerprint = fingerprint(order_id, today)
        log.error(
            message,
            *args,
            order_id,
            extra={"alert": DELIVERED_MESSAGE_ALERT, "order_id": order_id},
        )
