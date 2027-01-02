"""Organiser event cancellation side-effects (D3 + EVT-CANCELLATION-REFUND-JOBS).

Cancelling an event:

  1. enqueues one durable ``event_refund_jobs`` row per paid ticket order so the
     internal sweeper can call ``execute_refund`` asynchronously with
     provider-authoritative completion (Prompt F); and
  2. flags each paid order in ``audit_log`` (``MASS_REFUND_FLAG_ACTION``) so the
     escrow sweep and admin queue stay populated even if enqueue fails; and
  3. notifies every affected buyer and current ticket holder that the event was
     cancelled.

Outbound money is **not** sent in this HTTP path — the refund job sweeper moves
it. The escrow sweep continues to block organiser release for cancelled events.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from app.services.db_chunk import fetch_all_in, fetch_all_rows
from app.services.escrow.event_release import MASS_REFUND_FLAG_ACTION
from app.services.events.date_windows import format_lusaka_datetime
from app.services.events.refund_jobs import (
    SOURCE_KEY_V1,
    SOURCE_ORGANISER_CANCEL,
    enqueue_organiser_cancel_refund_job,
    load_customer_refund_destination,
    organiser_cancel_refund_amount_ngwee,
)
from app.services.notifications.events import emit_event
from app.services.orders.state import SYSTEM_ACTOR_ID

EVENT_CANCELLED_EVENT = "event_cancelled"
# A refund job in one of these states will still pay without anyone stepping in.
_LIVE_JOB_STATUSES = frozenset({"queued", "processing", "awaiting_payout"})
# The database cancellation trigger turns active credentials into ``void`` in
# the same transaction as the status change. Include those rows so transferred
# holders are still notified when this best-effort side-effect runs afterward.
_SOLD_TICKET_STATUSES = frozenset({"issued", "checked_in", "void"})


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


@dataclass(frozen=True, slots=True)
class EventCancellationResult:
    orders_flagged: int
    jobs_enqueued: int
    recipients_notified: int


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def _instance_ids(client: Any, event_id: str) -> list[str]:
    rows = fetch_all_rows(
        lambda: client.table("event_instances").select("id").eq("event_id", event_id)
    )
    return [str(row["id"]) for row in rows if row.get("id")]


def _format_event_date(raw: Any) -> str:
    if not isinstance(raw, str) or not raw.strip():
        return ""
    normalized = raw.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return raw.strip()
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return format_lusaka_datetime(parsed)


def _earliest_event_date(client: Any, event_id: str) -> str:
    resp = (
        client.table("event_instances")
        .select("starts_at")
        .eq("event_id", event_id)
        .order("starts_at")
        .limit(1)
        .execute()
    )
    rows = _rows(resp)
    if not rows:
        return ""
    return _format_event_date(rows[0].get("starts_at"))


def _refund_detail(refund_status: str) -> str:
    if refund_status == "queued":
        return "Your refund has been queued automatically."
    if refund_status == "review_required":
        # Also read by a buyer who was refunded earlier: say nothing about money sent or not.
        return "Your refund for this event has been marked for our team to check."
    return "No payment was found on your account for this event."


def _holder_ids(client: Any, instance_ids: list[str]) -> set[str]:
    rows = fetch_all_in(
        instance_ids,
        lambda chunk: (
            client.table("tickets").select("id, holder_user_id, status").in_("instance_id", chunk)
        ),
    )
    return {
        str(row["holder_user_id"])
        for row in rows
        if row.get("holder_user_id") and str(row.get("status") or "") in _SOLD_TICKET_STATUSES
    }


def _paid_orders(client: Any, instance_ids: list[str]) -> list[tuple[str, str]]:
    """[(order_id, customer_id)] for ticket orders on this event with a paid checkout.

    Every read goes through ``fetch_all_in``: a list cut short at 1,000 rows would leave
    some buyers without a refund job or a message.
    """
    tickets = fetch_all_in(
        instance_ids,
        lambda chunk: (
            client.table("order_item_tickets")
            .select("order_item_id, instance_id")
            .in_("instance_id", chunk)
        ),
        key="order_item_id",
    )
    order_item_ids = sorted({str(r["order_item_id"]) for r in tickets if r.get("order_item_id")})
    items = fetch_all_in(
        order_item_ids,
        lambda chunk: client.table("order_items").select("id, order_id").in_("id", chunk),
    )
    order_ids = sorted({str(r["order_id"]) for r in items if r.get("order_id")})
    orders = fetch_all_in(
        order_ids,
        lambda chunk: (
            client.table("orders").select("id, customer_id, checkout_group_id").in_("id", chunk)
        ),
    )
    group_ids = sorted({str(r["checkout_group_id"]) for r in orders if r.get("checkout_group_id")})
    payments = fetch_all_in(
        group_ids,
        lambda chunk: (
            client.table("payments")
            .select("id, checkout_group_id, status")
            .in_("checkout_group_id", chunk)
        ),
    )
    paid_groups = {
        str(r["checkout_group_id"]) for r in payments if str(r.get("status") or "") == "success"
    }
    return [
        (str(o["id"]), str(o.get("customer_id") or ""))
        for o in orders
        if str(o.get("checkout_group_id") or "") in paid_groups
    ]


def _already_flagged(client: Any, order_id: str) -> bool:
    resp = (
        client.table("audit_log")
        .select("id")
        .eq("entity_type", "order")
        .eq("entity_id", order_id)
        .eq("action", MASS_REFUND_FLAG_ACTION)
        .execute()
    )
    return bool(_rows(resp))


def _flag_refund(client: Any, *, order_id: str, event_id: str) -> bool:
    """Write the admin mass-refund flag for an order (idempotent). Returns True if new."""
    if _already_flagged(client, order_id):
        return False
    client.table("audit_log").insert(
        {
            "actor": SYSTEM_ACTOR_ID,
            "action": MASS_REFUND_FLAG_ACTION,
            "entity_type": "order",
            "entity_id": order_id,
            "before": None,
            "after": {"event_id": event_id, "order_id": order_id, "reason": "event_cancelled"},
        }
    ).execute()
    return True


def _has_live_job(client: Any, *, event_id: str, order_id: str) -> bool:
    rows = _rows(
        client.table("event_refund_jobs")
        .select("status")
        .eq("event_id", event_id)
        .eq("order_id", order_id)
        .eq("source", SOURCE_ORGANISER_CANCEL)
        .eq("source_key", SOURCE_KEY_V1)
        .execute()
    )
    return any(str(row.get("status") or "") in _LIVE_JOB_STATUSES for row in rows)


def _card_needs_review(
    service_client: ServiceRoleClient, *, order_id: str, customer_id: str
) -> bool:
    """A card payment with no proven Mobile Money number: the job will wait for support."""
    client = service_client.client
    orders = _rows(client.table("orders").select("checkout_group_id").eq("id", order_id).execute())
    group_id = orders[0].get("checkout_group_id") if orders else None
    payments = _rows(
        client.table("payments")
        .select("rail, status")
        .eq("checkout_group_id", group_id)
        .eq("status", "success")
        .execute()
    )
    if not any(row.get("rail") == "card" for row in payments):
        return False
    destination = load_customer_refund_destination(
        service_client, order_id=order_id, customer_id=customer_id
    )
    return destination is None


def _notify(
    client: Any,
    *,
    event_id: str,
    event_title: str,
    event_date: str,
    recipient_id: str,
    refund_status: str,
) -> None:
    emit_event(
        client,
        event=EVENT_CANCELLED_EVENT,
        entity_id=f"{event_id}:{recipient_id}",
        recipient_id=recipient_id,
        payload={
            "event_id": event_id,
            "event_title": event_title,
            "event_date": event_date,
            "refund_status": refund_status,
            "refund_detail": _refund_detail(refund_status),
        },
    )


def process_event_cancellation(
    service_client: ServiceRoleClient, *, event_id: str, event_title: str
) -> EventCancellationResult:
    """Enqueue refund jobs, flag paid orders, and notify buyers + holders. Idempotent."""
    client = service_client.client
    instance_ids = _instance_ids(client, event_id)
    orders = _paid_orders(client, instance_ids)
    event_date = _earliest_event_date(client, event_id)
    paid_buyers = {customer_id for _, customer_id in orders if customer_id}

    flagged = 0
    jobs_enqueued = 0
    # Buyers with any paid order whose refund is not certainly on its way.
    needs_review: set[str] = set()
    for order_id, customer_id in orders:
        if _flag_refund(client, order_id=order_id, event_id=event_id):
            flagged += 1
        if not customer_id:
            continue
        try:
            amount_ngwee = organiser_cancel_refund_amount_ngwee(order_id)
        except Exception:
            amount_ngwee = 0
        queued = False
        if amount_ngwee > 0:
            try:
                if enqueue_organiser_cancel_refund_job(
                    event_id=event_id,
                    order_id=order_id,
                    customer_id=customer_id,
                    amount_ngwee=amount_ngwee,
                ):
                    jobs_enqueued += 1
                    queued = True
                else:
                    queued = _has_live_job(client, event_id=event_id, order_id=order_id)
                if queued:
                    queued = not _card_needs_review(
                        service_client, order_id=order_id, customer_id=customer_id
                    )
            except Exception:
                # Best-effort — audit flag + escrow sweep still recover refunds.
                queued = False
        if not queued:
            needs_review.add(customer_id)

    recipients = {customer_id for _, customer_id in orders if customer_id}
    recipients |= _holder_ids(client, instance_ids)
    for recipient_id in sorted(recipients):
        if recipient_id not in paid_buyers:
            refund_status = "none"
        elif recipient_id in needs_review:
            refund_status = "review_required"
        else:
            refund_status = "queued"
        _notify(
            client,
            event_id=event_id,
            event_title=event_title,
            event_date=event_date,
            recipient_id=recipient_id,
            refund_status=refund_status,
        )

    return EventCancellationResult(
        orders_flagged=flagged,
        jobs_enqueued=jobs_enqueued,
        recipients_notified=len(recipients),
    )
