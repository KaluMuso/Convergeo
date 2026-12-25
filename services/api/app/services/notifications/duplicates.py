"""Rows whose message another outbox row already carries."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from app.logging import error_fields
from app.services.notifications.dedupe import build_dedupe_key

logger = logging.getLogger(__name__)


def covered_by_order_confirmed(
    client: Any, template: str | None, payload: Mapping[str, Any]
) -> bool:
    """True for the status row of an acceptance that ``order_confirmed`` also announces.

    A vendor accepting an order queues both rows, which reached the buyer as two emails.
    If the lookup fails, or ``order_confirmed`` was never queued, this row is still sent.
    """
    if template != "order_status_changed" or payload.get("to_status") != "confirmed":
        return False
    order_id = str(payload.get("order_id") or "")
    if not order_id:
        return False
    try:
        response = (
            client.table("notification_outbox")
            .select("id")
            .eq("dedupe_key", build_dedupe_key("order_confirmed", order_id, "whatsapp"))
            .limit(1)
            .execute()
        )
    except Exception:
        logger.warning("order_confirmed lookup failed", extra=error_fields())
        return False
    return bool(getattr(response, "data", None))
