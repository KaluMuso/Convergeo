"""Last-moment checks on an order message, read from the order just before it is sent.

A message can wait in the outbox (pacing, retries) while the order moves on. A message that
would now describe the order wrongly is dropped with a reason; one that is merely late but
still true goes out. Unknown or unreadable orders never drop a message on their own: an
unreadable order raises ``SendCheckUnavailable`` so the caller retries.
"""

from __future__ import annotations

import logging
from typing import Any

from app.logging import error_fields

logger = logging.getLogger(__name__)

_ALL = frozenset(
    {"placed", "confirmed", "processing", "ready", "shipped", "delivered", "completed", "cancelled"}
)

#: Order statuses at which each message is out of date (it would now say something untrue).
#: Anything not listed here is late but still true.
STALE_AT_STATUS: dict[str, frozenset[str]] = {
    # "accepted" stays true once the order moves on; it is false only for a cancelled order.
    "order_confirmed": frozenset({"cancelled"}),
    # "on the way" is wrong once the order arrived, was collected or was cancelled.
    "order_shipped": frozenset({"delivered", "completed", "cancelled"}),
    # "ready to collect" is true only while the order is still ready.
    "order_ready_pickup": frozenset({"shipped", "delivered", "completed", "cancelled"}),
    "order_delivered": frozenset({"cancelled"}),
    # "cancelled" is true only for a cancelled order.
    "order_cancelled": _ALL - {"cancelled"},
    # The shop does not need to hear about an order that no longer exists.
    "vendor_new_order": frozenset({"cancelled"}),
}


#: The order's forward path. A status update that names a step the order has already passed
#: (a "being prepared" email for an order that has shipped) describes an old status.
_FORWARD = ("placed", "confirmed", "processing", "ready", "shipped", "delivered", "completed")
_LIVE_STEPS = frozenset({"confirmed", "processing", "ready", "shipped"})


def _stale_statuses(template: str | None, payload: dict[str, Any]) -> frozenset[str]:
    if template == "order_status_changed":
        # The same rule as the WhatsApp messages above, for the status email.
        to_status = payload.get("to_status")
        if to_status not in _LIVE_STEPS:
            return frozenset()
        later = frozenset(_FORWARD[_FORWARD.index(str(to_status)) + 1 :])
        return later | {"cancelled"}
    return STALE_AT_STATUS.get(template or "", frozenset())


class SendCheckUnavailable(Exception):
    """The order could not be read; keep the row pending and try again."""


def stale_reason(client: Any, template: str | None, payload: dict[str, Any]) -> str | None:
    """A short reason when the message no longer describes its order, else None."""
    stale_statuses = _stale_statuses(template, payload)
    order_id = payload.get("order_id")
    if not stale_statuses or not isinstance(order_id, str) or not order_id:
        return None
    try:
        response = (
            client.table("orders").select("status").eq("id", order_id).maybe_single().execute()
        )
    except Exception as exc:
        logger.warning("order status read failed before send", extra=error_fields())
        raise SendCheckUnavailable(type(exc).__name__) from exc
    data = getattr(response, "data", None)
    row = data[0] if isinstance(data, list) and data else data
    status = row.get("status") if isinstance(row, dict) else None
    if isinstance(status, str) and status in stale_statuses:
        return f"order_now_{status}"
    return None
