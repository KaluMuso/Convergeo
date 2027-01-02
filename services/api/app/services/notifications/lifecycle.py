"""Best-effort lifecycle notifications, emitted AFTER the state change has committed.

Each ``notify_*`` helper loads the facts it needs, then enqueues through
``emit_event`` / ``emit_order_lifecycle`` (outbox, ``UNIQUE(dedupe_key)``), so a retry of
the same transition is an idempotent no-op. Every helper swallows and logs any failure:
a notification problem must never roll back or block an order, payment, payout, dispute
or ticket transition that already committed.
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.site_url import public_site_url
from app.logging import error_fields
from app.services.notifications.events import emit_event
from app.services.orders.delivered_email import (
    enqueue_delivered_email,
    order_delivered_email_enabled,
)
from app.services.orders.email_context import order_links
from app.services.orders.events import emit_order_lifecycle

logger = logging.getLogger(__name__)

_DISPUTE_RESOLUTION_COPY = {
    "resolved_refund": "We refunded you.",
    "resolved_release": "The order stands and the vendor was paid.",
    "resolved_partial": "A partial refund was agreed.",
    "rejected": "The dispute was closed without a refund.",
}


def _site() -> str:
    return public_site_url()


def _short_ref(order_id: str) -> str:
    return str(order_id)[:8].upper()


def _service_client(client: Any | None) -> Any:
    if client is not None:
        return client
    from app.supabase_client import get_supabase_service_client

    return get_supabase_service_client().client


def _one(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return None


def _order_row(client: Any, order_id: str) -> dict[str, Any] | None:
    return _one(
        client.table("orders")
        .select("id, vendor_id, customer_id")
        .eq("id", order_id)
        .maybe_single()
        .execute()
    )


def _emit_order_event(
    event: str,
    order_id: str,
    *,
    client: Any | None = None,
    entity_id: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    try:
        service = _service_client(client)
        row = _order_row(service, order_id)
        if row is None:
            return
        emit_order_lifecycle(
            service,
            event=event,
            order_row={**row, "reference": _short_ref(order_id)},
            extra=extra,
            entity_id=entity_id,
        )
    except Exception:
        logger.warning("notification %s failed for order %s", event, order_id, extra=error_fields())


def _confirmed_order_extras(client: Any, order_id: str, vendor_id: str | None) -> dict[str, Any]:
    """Facts the customer's "order accepted" message needs: total and shop name.

    ``orders`` has no total column, so it is the order lines plus the delivery fee minus the coupon
    discount: the same total the customer's order page shows. Raises when the lines cannot be
    read, so a wrong or missing total is never sent: the caller logs and no outbox row is queued.
    """
    items = _rows_of(
        client.table("order_items")
        .select("qty, unit_price_ngwee")
        .eq("order_id", order_id)
        .execute()
    )
    if not items:
        raise ValueError(f"order {order_id} has no readable lines")
    total = sum(int(row["qty"]) * int(row["unit_price_ngwee"]) for row in items)
    order = _one(
        client.table("orders")
        .select("delivery_fee_ngwee, coupon_discount_ngwee, cod")
        .eq("id", order_id)
        .maybe_single()
        .execute()
    )
    total += int((order or {}).get("delivery_fee_ngwee") or 0)
    # Net of the coupon, exactly what the customer's order page shows as the total.
    discount = (order or {}).get("coupon_discount_ngwee")
    if isinstance(discount, int) and not isinstance(discount, bool) and discount > 0:
        total -= discount
    total = max(total, 0)
    # The links are set here too: the email-context lookup is best effort and can come back
    # empty, and the WhatsApp message cannot render without its track link.
    extras: dict[str, Any] = {"total_ngwee": total, **order_links(order_id)}
    # Whether the customer pays cash on delivery. The message only says the money is held when
    # this is known to be False; missing means no claim at all (#1956).
    cod = (order or {}).get("cod")
    if isinstance(cod, bool):
        extras["cod"] = cod
    if vendor_id:
        vendor = _one(
            client.table("vendors")
            .select("display_name")
            .eq("id", vendor_id)
            .maybe_single()
            .execute()
        )
        name = (vendor or {}).get("display_name")
        if isinstance(name, str) and name.strip():
            extras["vendor_name"] = name.strip()
    return extras


def _rows_of(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


def _queue_confirmed_without_total(order_id: str, *, client: Any | None = None) -> None:
    """Email "confirmed by the seller" with no amount; a row that cannot be queued is logged."""
    try:
        from app.services.notifications.dedupe import enqueue_outbox_row

        service = _service_client(client)
        order = _order_row(service, order_id)
        if order is None or not order.get("customer_id"):
            return
        enqueue_outbox_row(
            service,
            event_type="order_status_changed",
            entity_id=f"{order_id}:confirmed",
            channel="email",
            template="order_status_changed",
            payload={
                "order_id": order_id,
                "customer_id": str(order["customer_id"]),
                "to_status": "confirmed",
                **order_links(order_id),
            },
        )
    except Exception as exc:
        logger.error(
            "confirmed email without total not queued",
            extra={
                "alert": "order_confirmed_not_queued",
                "order_id": order_id,
                "error_type": type(exc).__name__,
            },
        )


def notify_order_transition(order_id: str, to_status: str, *, client: Any | None = None) -> None:
    """Customer order_confirmed / delivered / cancelled / completed, after the commit."""
    if to_status == "confirmed":
        # The vendor accepted: tell the customer on WhatsApp ("order_accepted" when the V2
        # templates are on). Cash-on-delivery orders reach this too, so a COD customer hears
        # back instead of getting only the unmapped order_status_changed row.
        try:
            service = _service_client(client)
            order = _order_row(service, order_id)
            extras = _confirmed_order_extras(
                service,
                order_id,
                str(order["vendor_id"]) if order and order.get("vendor_id") else None,
            )
        except Exception:
            # The total could not be read. Never guess one: send the true, simpler "confirmed"
            # status email (no amount) so the buyer still hears the order was accepted.
            logger.warning(
                "order_confirmed context failed for order %s", order_id, extra=error_fields()
            )
            _queue_confirmed_without_total(order_id, client=client)
            return
        _emit_order_event("order_confirmed", order_id, client=client, extra=extras)
    elif to_status == "delivered":
        # Email first (behind its flag), then WhatsApp once per delivery (deduped): a dispatch
        # run between the two must not find the WhatsApp row alone and send the buyer a second
        # delivered email. The SLA watch in logistics/alerts.py is a backstop.
        if order_delivered_email_enabled():
            try:
                enqueue_delivered_email(_service_client(client), order_id)
            except Exception:
                logger.warning(
                    "delivered email failed for order %s", order_id, extra=error_fields()
                )
        try:
            site = _site()
            _emit_order_event(
                "order_delivered",
                order_id,
                client=client,
                extra={"review_url": f"{site}/account/orders/{order_id}"},
            )
        except Exception:
            logger.warning(
                "order_delivered notification failed for order %s", order_id, extra=error_fields()
            )
    elif to_status == "cancelled":
        _emit_order_event("order_cancelled", order_id, client=client)
    elif to_status == "completed":
        _emit_order_event(
            "order_completed",
            order_id,
            client=client,
            extra={"order_url": f"{_site()}/en/account/orders/{order_id}"},
        )


def notify_payment_failed(payment_id: str, *, client: Any | None = None) -> None:
    """payment_failed to the paying customer; one per failed payment attempt."""
    try:
        service = _service_client(client)
        payment = _one(
            service.table("payments")
            .select("id, checkout_group_id, amount_ngwee")
            .eq("id", payment_id)
            .maybe_single()
            .execute()
        )
        if payment is None or not payment.get("checkout_group_id"):
            return
        group = _one(
            service.table("checkout_groups")
            .select("customer_id")
            .eq("id", str(payment["checkout_group_id"]))
            .maybe_single()
            .execute()
        )
        customer_id = group.get("customer_id") if group else None
        amount = payment.get("amount_ngwee")
        if not customer_id or not isinstance(amount, int):
            return
        emit_event(
            service,
            event="payment_failed",
            entity_id=payment_id,
            recipient_id=str(customer_id),
            payload={
                "payment_id": payment_id,
                "checkout_group_id": str(payment["checkout_group_id"]),
                "amount_ngwee": amount,
                "retry_url": f"{_site()}/en/account/orders",
            },
        )
    except Exception:
        logger.warning(
            "payment_failed notification failed for %s", payment_id, extra=error_fields()
        )


def _destination_label(vendor: dict[str, Any]) -> str:
    msisdn = str(vendor.get("payout_msisdn") or "")
    rail = str(vendor.get("payout_rail") or "").strip().upper()
    digits = "".join(ch for ch in msisdn if ch.isdigit())
    if len(digits) >= 4:
        return f"{rail + ' ' if rail else ''}number ending {digits[-4:]}"
    return "Mobile Money number"


def notify_vendor_payout(payout_id: str, *, sent: bool, client: Any | None = None) -> None:
    """payout_sent / payout_failed to the vendor owner. Customer refund payouts are skipped."""
    try:
        service = _service_client(client)
        payout = _one(
            service.table("payouts")
            .select("id, vendor_id, amount_ngwee, resolve_snapshot")
            .eq("id", payout_id)
            .maybe_single()
            .execute()
        )
        if payout is None:
            return
        snapshot = payout.get("resolve_snapshot")
        if isinstance(snapshot, dict) and snapshot.get("kind") == "customer_refund":
            return
        amount = payout.get("amount_ngwee")
        if not payout.get("vendor_id") or not isinstance(amount, int):
            return
        vendor = _one(
            service.table("vendors")
            .select("owner_user_id, payout_msisdn, payout_rail")
            .eq("id", str(payout["vendor_id"]))
            .maybe_single()
            .execute()
        )
        owner = vendor.get("owner_user_id") if vendor else None
        if vendor is None or not owner:
            return
        payload: dict[str, Any] = {
            "payout_id": payout_id,
            "vendor_id": str(payout["vendor_id"]),
            "amount_ngwee": amount,
        }
        from app.services.payouts.policy import sent_amount_ngwee, snapshot_fee_ngwee

        fee = snapshot_fee_ngwee(snapshot)
        # Gross payout − transfer fee = net sent (fee 0 when the platform absorbs it).
        payload["fee_ngwee"] = fee
        payload["net_ngwee"] = sent_amount_ngwee(amount, snapshot)
        if sent:
            payload["destination_label"] = _destination_label(vendor)
        emit_event(
            service,
            event="payout_sent" if sent else "payout_failed",
            entity_id=payout_id,
            recipient_id=str(owner),
            payload=payload,
        )
    except Exception:
        logger.warning("payout notification failed for %s", payout_id, extra=error_fields())


def notify_dispute_opened(dispute_id: str, order_id: str, *, client: Any | None = None) -> None:
    _emit_order_event("dispute_opened", order_id, client=client, entity_id=dispute_id)


def notify_dispute_resolved(
    dispute_id: str, order_id: str, status: str, *, client: Any | None = None
) -> None:
    _emit_order_event(
        "dispute_resolved",
        order_id,
        client=client,
        entity_id=dispute_id,
        extra={"resolution_summary": _DISPUTE_RESOLUTION_COPY.get(status, "")}
        if status in _DISPUTE_RESOLUTION_COPY
        else None,
    )


def notify_tickets_issued(order_id: str, event_title: str, *, client: Any | None = None) -> None:
    """ticket_issued: one message per order (dedupe entity = order id)."""
    _emit_order_event(
        "ticket_issued",
        order_id,
        client=client,
        extra={
            "event_title": event_title or "your event",
            "ticket_url": f"{_site()}/en/account/tickets",
        },
    )


__all__ = [
    "notify_dispute_opened",
    "notify_dispute_resolved",
    "notify_order_transition",
    "notify_payment_failed",
    "notify_tickets_issued",
    "notify_vendor_payout",
]
