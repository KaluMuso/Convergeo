"""Lifecycle → notification registry.

Single source of truth mapping every documented domain lifecycle event to the
notification (template + audience + channel) it emits — or to ``None`` when the
event is intentionally silent (no template built yet / no customer-facing
message). Keeping silent events as explicit keys makes coverage auditable: the
coverage test asserts that no documented event is missing from this registry.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from app.services.notifications.dedupe import enqueue_outbox_row


class Audience(StrEnum):
    CUSTOMER = "customer"
    VENDOR = "vendor"


@dataclass(frozen=True, slots=True)
class NotificationMapping:
    template: str
    audience: Audience
    channel: str = "whatsapp"


# Domain lifecycle event → mapping. ``None`` = intentionally silent (still an
# auditable coverage entry). Only templates that EXIST in the WhatsApp template
# registry are mapped; everything else stays ``None`` until its template ships.
EVENT_REGISTRY: dict[str, NotificationMapping | None] = {
    # --- Orders ---------------------------------------------------------
    "order_placed": NotificationMapping("vendor_new_order", Audience.VENDOR),
    "order_confirmed": NotificationMapping("order_confirmed", Audience.CUSTOMER),
    "order_processing": None,  # no "processing" template built yet
    "order_ready_pickup": NotificationMapping("order_ready_pickup", Audience.CUSTOMER),
    "order_shipped": NotificationMapping("order_shipped", Audience.CUSTOMER),
    "order_delivered": NotificationMapping("order_delivered", Audience.CUSTOMER),
    "order_completed": NotificationMapping("order_completed", Audience.CUSTOMER),
    "order_cancelled": NotificationMapping("order_cancelled", Audience.CUSTOMER),
    # --- Payments -------------------------------------------------------
    "payment_received": NotificationMapping("payment_received", Audience.CUSTOMER),
    "payment_failed": NotificationMapping("payment_failed", Audience.CUSTOMER),
    "payout_sent": NotificationMapping("payout_sent", Audience.VENDOR),
    "payout_failed": NotificationMapping("payout_failed", Audience.VENDOR),
    "refund_sent": NotificationMapping("refund_sent", Audience.CUSTOMER),
    # --- KYC ------------------------------------------------------------
    "kyc_approved": None,  # email-only path handled elsewhere; no WA template
    "kyc_rejected": None,  # email-only path handled elsewhere; no WA template
    # --- Disputes -------------------------------------------------------
    # Vendor is told a dispute was opened on their order; the customer who opened it
    # already sees the in-app confirmation.
    "dispute_opened": NotificationMapping("dispute_opened", Audience.VENDOR),
    "dispute_resolved": NotificationMapping("dispute_resolved", Audience.CUSTOMER),
    # --- Events / ticketing --------------------------------------------
    "event_cancelled": NotificationMapping("event_cancelled", Audience.CUSTOMER),
    "event_schedule_changed": NotificationMapping("event_schedule_changed", Audience.CUSTOMER),
    "ticket_issued": NotificationMapping("ticket_issued", Audience.CUSTOMER),
    "ticket_transferred": None,  # ticket templates not built yet
    # --- Services / RFQ -------------------------------------------------
    # Reuses the already-approved RFQ templates (no new Meta submission needed).
    "quote_received": NotificationMapping("rfq_quoted", Audience.CUSTOMER),
    "quote_accepted": NotificationMapping("service_quote_accepted", Audience.VENDOR),
}


def documented_events() -> frozenset[str]:
    """All lifecycle event names the registry is aware of (mapped or silent)."""
    return frozenset(EVENT_REGISTRY)


def emit_event(
    client: Any,
    *,
    event: str,
    entity_id: str,
    recipient_id: str,
    payload: dict[str, Any],
) -> dict[str, Any] | None:
    """Enqueue the notification for a domain lifecycle event.

    Raises ``ValueError`` if the event is not a documented key (the coverage
    test relies on this). Returns ``None`` for silent (``None``-mapped) events
    and for dedupe collisions; otherwise returns the inserted outbox row.
    """
    if event not in EVENT_REGISTRY:
        msg = f"unmapped domain event: {event}"
        raise ValueError(msg)

    mapping = EVENT_REGISTRY[event]
    if mapping is None:
        return None

    return enqueue_outbox_row(
        client,
        event_type=event,
        entity_id=entity_id,
        channel=mapping.channel,
        template=mapping.template,
        payload={**payload, "recipient_id": recipient_id},
    )
