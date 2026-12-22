"""Batch H — notification event × business-type fixture payloads (tests only)."""

from __future__ import annotations

from typing import Any, Literal

from app.services.notifications.events import EVENT_REGISTRY

BusinessType = Literal["shop", "wholesaler", "service", "event", "transporter"]

MAX_WHATSAPP_PARAMETER_CHARS = 1024

FIXTURE_TO = "+260971234567"
FIXTURE_ORDER = "ORD8F1A2B3"
FIXTURE_TRACK = "https://vergeo5.com/en/account/orders/ord-8f1a2b3"
MONEY_NGEWEE = 123_456

_COMMERCE_EVENTS = frozenset(
    {
        "order_placed",
        "order_confirmed",
        "order_ready_pickup",
        "order_shipped",
        "order_delivered",
        "order_completed",
        "order_cancelled",
        "payment_received",
        "payment_failed",
        "payout_sent",
        "payout_failed",
        "dispute_opened",
        "dispute_resolved",
    }
)

# Lifecycle keys from ``EVENT_REGISTRY`` plus transporter-only template events.
EVENTS_BY_BUSINESS_TYPE: dict[BusinessType, frozenset[str]] = {
    "shop": _COMMERCE_EVENTS,
    "wholesaler": _COMMERCE_EVENTS,
    "service": frozenset(
        {
            "quote_received",
            "quote_accepted",
            "order_placed",
            "order_confirmed",
            "payment_received",
            "payout_sent",
            "payout_failed",
        }
    ),
    "event": frozenset(
        {
            "event_cancelled",
            "event_schedule_changed",
            "ticket_issued",
        }
    ),
    "transporter": frozenset(
        {
            "courier_dispatch_request",
            "dispatch_stale_alert",
        }
    ),
}

_TRANSPORTER_TEMPLATE_EVENTS = frozenset(EVENTS_BY_BUSINESS_TYPE["transporter"])


def iter_event_business_pairs() -> list[tuple[BusinessType, str]]:
    pairs: list[tuple[BusinessType, str]] = []
    for business_type, events in EVENTS_BY_BUSINESS_TYPE.items():
        for event in sorted(events):
            pairs.append((business_type, event))
    return pairs


def template_for_event(event: str) -> str:
    if event in _TRANSPORTER_TEMPLATE_EVENTS:
        return event
    mapping = EVENT_REGISTRY.get(event)
    if mapping is None:
        msg = f"unmapped event for Batch H: {event!r}"
        raise KeyError(msg)
    return mapping.template


def payload_for_event(*, business_type: BusinessType, event: str) -> dict[str, Any]:
    """Rich outbox payload for ``template_for_event(event)`` with business-type flavour."""
    payload: dict[str, Any] = {
        "to": FIXTURE_TO,
        "locale": "en",
        "order_reference": FIXTURE_ORDER,
        "recipient_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
    }

    if business_type == "wholesaler":
        payload["product_title"] = "Cooking oil 20L (wholesale carton ×12)"
        payload["quantity"] = 48
        payload["total_ngwee"] = MONEY_NGEWEE * 24
        payload["amount_ngwee"] = MONEY_NGEWEE * 24
    elif business_type == "shop":
        payload["product_title"] = "Samsung A15 128GB"
        payload["quantity"] = 2
        payload["total_ngwee"] = MONEY_NGEWEE
        payload["amount_ngwee"] = MONEY_NGEWEE
    elif business_type == "service":
        payload["category"] = "plumbing"
        payload["service_area"] = "Lusaka"
        payload["description_preview"] = "Burst pipe under kitchen sink"
        payload["quote_price_ngwee"] = MONEY_NGEWEE
        payload["deposit_ngwee"] = 50_000
        payload["total_job_ngwee"] = MONEY_NGEWEE * 2
        payload["product_title"] = "Emergency plumbing call-out"
        payload["quantity"] = 1
        payload["total_ngwee"] = MONEY_NGEWEE
        payload["amount_ngwee"] = MONEY_NGEWEE
    elif business_type == "event":
        payload["event_title"] = "Lusaka Jazz Night"
        payload["event_date"] = "15 Aug 2026, 18:00"
        payload["venue"] = "Mulungushi International Conference Centre"
        payload["ticket_url"] = "https://vergeo5.com/en/account/tickets"
        payload["refund_detail"] = "Refund queued for review; no payout sent yet."
    elif business_type == "transporter":
        payload["pickup_line"] = "Kamwala Trading - Stand 12, Lusaka"
        payload["dropoff_line"] = "Woodlands Stage, opposite Total filling station"
        payload["items_line"] = "2 × Samsung A15 (fragile)"
        payload["cod_line"] = "Collect cash on delivery: K1,234.56"
        payload["contacts_line"] = "Pickup +260970000001; Customer +260970000002"
        payload["courier_name"] = "TownStar Couriers"
        payload["minutes_waiting"] = 47

    template = template_for_event(event)

    if template == "order_confirmed":
        payload.setdefault("total_ngwee", MONEY_NGEWEE)
        payload["track_url"] = FIXTURE_TRACK
    elif template == "payment_received":
        payload.setdefault("amount_ngwee", MONEY_NGEWEE)
    elif template == "order_shipped":
        payload["tracking_info"] = f"Driver en route — track: {FIXTURE_TRACK}"
    elif template == "order_ready_pickup":
        payload["pickup_details"] = (
            "Collect at Kamwala Trading, stand 12. Show QR on the order page."
        )
    elif template == "order_delivered":
        payload["review_url"] = f"{FIXTURE_TRACK}/review"
    elif template == "vendor_new_order":
        payload.setdefault("product_title", "Samsung A15 128GB")
        payload.setdefault("quantity", 2)
    elif template == "order_cancelled":
        payload["refund_detail"] = "Your refund is being processed."
    elif template in {"payment_failed", "payout_failed"}:
        payload.setdefault("amount_ngwee", MONEY_NGEWEE)
    elif template == "payout_sent":
        payload.setdefault("amount_ngwee", MONEY_NGEWEE)
        payload["fee_ngwee"] = 850
        payload["net_ngwee"] = payload["amount_ngwee"] - 850
        payload["destination_label"] = "MTN number ending 1234"
    elif template == "order_completed":
        payload["order_url"] = FIXTURE_TRACK
    elif template == "ticket_issued":
        payload.setdefault("event_title", "Lusaka Jazz Night")
        payload.setdefault("ticket_url", "https://vergeo5.com/en/account/tickets")
    elif template == "dispute_resolved":
        payload["resolution_summary"] = "We refunded you in full."
    elif template == "rfq_quoted":
        payload.setdefault("quote_price_ngwee", MONEY_NGEWEE)
    elif template == "service_quote_accepted":
        payload.setdefault("deposit_ngwee", 50_000)
        payload.setdefault("total_job_ngwee", MONEY_NGEWEE * 2)
    elif template == "event_cancelled":
        payload.setdefault("event_title", "Lusaka Jazz Night")
        payload.setdefault("event_date", "15 Aug 2026, 18:00")
        payload.setdefault(
            "refund_detail",
            "Your refund has been queued for review; no payout has been sent yet.",
        )
    elif template == "event_schedule_changed":
        payload.setdefault("event_title", "Lusaka Jazz Night")
        payload.setdefault("event_date", "20 Aug 2026, 18:00")
        payload.setdefault("venue", "Lusaka Showgrounds")

    return payload
