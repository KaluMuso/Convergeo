"""In-app notices for the pay-later flow (reminder before expiry, notice after auto-cancel).

In-app only on purpose: nothing here emails, SMS or WhatsApps a real user. Each notice is
written through ``write_in_app`` with a stable dedupe key per order, so repeating a job
tick never produces a second bell row. Never raises: a notification problem must not
block the sweeper or an order transition that already committed.
"""

from __future__ import annotations

import logging
from typing import Any

from app.services.notifications.inventory import write_in_app

logger = logging.getLogger(__name__)

REMINDER_TEMPLATE = "unpaid_order_reminder"
EXPIRED_TEMPLATE = "unpaid_order_expired"


def _service_client(client: Any | None) -> Any:
    if client is not None:
        return client
    from app.supabase_client import get_supabase_service_client

    return get_supabase_service_client().client


def _customer_id(client: Any, order_id: str) -> str | None:
    response = (
        client.table("orders").select("customer_id").eq("id", order_id).maybe_single().execute()
    )
    data = getattr(response, "data", None)
    if isinstance(data, list):
        data = data[0] if data else None
    value = data.get("customer_id") if isinstance(data, dict) else None
    return str(value) if value else None


def _notify(template: str, order_id: str, client: Any | None) -> bool:
    try:
        service = _service_client(client)
        customer_id = _customer_id(service, order_id)
        if not customer_id:
            return False
        return write_in_app(
            service,
            template=template,
            # write_in_app drops the last ":" segment, so the stored key is template:order.
            dedupe_key=f"{template}:{order_id}:in_app",
            payload={"order_id": order_id, "customer_id": customer_id, "recipient_id": customer_id},
        )
    except Exception:
        logger.warning("%s notice failed for %s", template, order_id, exc_info=True)
        return False


def notify_unpaid_reminder(order_id: str, *, client: Any | None = None) -> bool:
    return _notify(REMINDER_TEMPLATE, order_id, client)


def notify_unpaid_expired(order_id: str, *, client: Any | None = None) -> bool:
    return _notify(EXPIRED_TEMPLATE, order_id, client)
