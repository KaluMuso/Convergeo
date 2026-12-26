"""Thin order-lifecycle emitter: resolve recipient by audience, then emit."""

from __future__ import annotations

import logging
from typing import Any

from app.services.analytics.funnel import record_event_best_effort
from app.services.notifications.adapters.email import order_emails_v2_enabled
from app.services.notifications.events import (
    EVENT_REGISTRY,
    Audience,
    emit_event,
)
from app.services.orders.email_context import build_order_email_context
from app.services.orders.email_recommendations import related_picks
from app.services.orders.service_orders import paid_service_notice

logger = logging.getLogger(__name__)

# Events whose email carries a 'You may also like' block.
_RECOMMENDATION_EVENTS = frozenset({"order_confirmed", "order_delivered"})

# Money fields (integer ngwee) copied into the notification payload when present.
_MONEY_KEYS: tuple[str, ...] = (
    "total_ngwee",
    "amount_ngwee",
    "delivery_fee_ngwee",
)


def _short_reference(order_id: str) -> str:
    """Short order number customers see (``2D9521A0``); never the full UUID."""
    return order_id.replace("-", "")[:8].upper()


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return None


def _resolve_vendor_owner(client: Any, vendor_id: str) -> str | None:
    response = (
        client.table("vendors").select("owner_user_id").eq("id", vendor_id).maybe_single().execute()
    )
    row = _single_row(response)
    if row is None:
        return None
    owner = row.get("owner_user_id")
    return str(owner) if owner else None


def _resolve_recipient(
    client: Any,
    *,
    audience: Audience,
    order_row: dict[str, Any],
) -> str | None:
    if audience is Audience.VENDOR:
        vendor_id = order_row.get("vendor_id")
        if not vendor_id:
            return None
        return _resolve_vendor_owner(client, str(vendor_id))
    customer_id = order_row.get("customer_id")
    return str(customer_id) if customer_id else None


def _agreed_to_marketing_email(client: Any, recipient_id: str) -> bool:
    """Whether this customer may see 'You may also like', which counts as marketing.

    Always ``False`` for now: nothing on record proves a marketing opt-in, because the
    general email preference defaults to on and is stored without the customer choosing
    it. This is the one place to connect a real opt-in once it exists.
    """
    return False


def emit_order_lifecycle(
    client: Any,
    *,
    event: str,
    order_row: dict[str, Any],
    extra: dict[str, Any] | None = None,
    entity_id: str | None = None,
) -> dict[str, Any] | None:
    """Emit the notification for an order lifecycle event, or ``None`` if silent.

    ``entity_id`` overrides the dedupe entity (default: the order id) for events that
    can legitimately repeat on one order, e.g. a second dispute.
    """
    mapping = EVENT_REGISTRY.get(event)
    if mapping is None:
        # Silent (documented) event returns None; an unknown event raises
        # ValueError inside emit_event (recipient/payload unused when silent).
        return emit_event(
            client,
            event=event,
            entity_id=str(order_row.get("id", "")),
            recipient_id="",
            payload={},
        )

    order_id = str(order_row.get("id", ""))
    recipient_id = _resolve_recipient(client, audience=mapping.audience, order_row=order_row)
    if not recipient_id:
        return None

    if event == "order_placed":
        # A paid service is a job to start, not a parcel to pack.
        try:
            service = paid_service_notice(client, order_id)
        except Exception:
            # The shop must hear about a paid order even when this lookup fails.
            logger.exception("order_events.service_lookup_failed")
            service = None
        if service is not None:
            service_entity, service_payload = service
            return emit_event(
                client,
                event="quote_accepted",
                entity_id=service_entity,
                recipient_id=recipient_id,
                payload={
                    **service_payload,
                    "order_id": order_id,
                    "vendor_id": str(order_row.get("vendor_id") or ""),
                },
            )

    payload: dict[str, Any] = {
        "order_id": order_id,
        "order_reference": str(order_row.get("reference") or _short_reference(order_id)),
    }
    for key in _MONEY_KEYS:
        value = order_row.get(key)
        if isinstance(value, int):
            payload[key] = value
    if mapping.audience is Audience.CUSTOMER:
        # Items, photo, address label and links for rich emails; {} on any failure.
        payload.update(build_order_email_context(client, order_id))
        if (
            event in _RECOMMENDATION_EVENTS
            and order_emails_v2_enabled()
            and _agreed_to_marketing_email(client, recipient_id)
        ):
            picks = related_picks(client, order_id, template=mapping.template)
            if picks:
                payload["recommendations"] = picks
    if extra:
        payload.update(extra)

    return emit_event(
        client,
        event=event,
        entity_id=entity_id or order_id,
        recipient_id=recipient_id,
        payload=payload,
    )


def emit_payment_start_funnel(
    *,
    checkout_group_id: str,
    customer_id: str,
    snapshot: dict[str, Any],
) -> dict[str, Any] | None:
    """Record payment_start when the customer initiates payment."""
    return record_event_best_effort(
        stage="payment_start",
        checkout_group_id=checkout_group_id,
        customer_id=customer_id,
        snapshot=snapshot,
    )


def emit_order_placed_funnel(
    *,
    checkout_group_id: str,
    customer_id: str,
    snapshot: dict[str, Any],
) -> dict[str, Any] | None:
    """Record order_placed when checkout completes into orders."""
    return record_event_best_effort(
        stage="order_placed",
        checkout_group_id=checkout_group_id,
        customer_id=customer_id,
        snapshot=snapshot,
    )
