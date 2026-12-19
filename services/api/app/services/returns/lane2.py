"""Lane-2 (change-of-mind) returns — eligibility, fee breakdown, return creation."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Protocol, cast

from app.errors import AppError
from app.services.payouts.gate import assert_customer_refund_allowed
from app.services.refunds.config import load_restocking_fee_bps
from app.services.refunds.constants import ACTIVE_REFUND_STATUSES
from app.services.refunds.execute import (
    RefundExecutionResult,
    _cod_cash_collected,
    _coupon_share,
    _order_is_cod,
    execute_refund,
)
from app.services.refunds.math import compute_lane2_refund, normalize_restocking_fee_bps
from app.services.refunds.payout_port import CustomerRail
from app.services.returns.lane1 import load_verified_refund_destination
from postgrest.exceptions import APIError

# Pilot rule (King, 18 Dec 2026): a change-of-mind return refunds the full item price with
# no deductions (no outbound delivery, no return transport, no restocking fee) and
# Convergeo pays the return trip. Set False to restore the fee-based lane-2 math.
CHANGE_OF_MIND_FULL_ITEM_REFUND = True

MIN_RETURN_WINDOW_HOURS = 48
MAX_RETURN_WINDOW_HOURS = 168
DEFAULT_RETURN_WINDOW_HOURS = 48

IneligibleReason = Literal[
    "order_item_not_found",
    "owner_mismatch",
    "listing_not_returnable",
    "return_window_expired",
    "order_not_delivered",
    "unused_not_declared",
]

logger = logging.getLogger(__name__)


class ServiceRoleClient(Protocol):
    client: Any


@dataclass(frozen=True, slots=True)
class Lane2Eligibility:
    eligible: bool
    reason: IneligibleReason | None = None
    return_window_hours: int | None = None


@dataclass(frozen=True, slots=True)
class Lane2Breakdown:
    item: int
    outbound_delivery: int
    return_transport: int
    restocking: int
    refund_ngwee: int

    def as_dict(self) -> dict[str, int]:
        return {
            "item": self.item,
            "outbound_delivery": self.outbound_delivery,
            "return_transport": self.return_transport,
            "restocking": self.restocking,
            "refund_ngwee": self.refund_ngwee,
        }


@dataclass(frozen=True, slots=True)
class Lane2ReturnRecord:
    return_id: str
    order_id: str
    order_item_id: str
    fee_breakdown: dict[str, int]
    refund: RefundExecutionResult | None


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [cast(dict[str, Any], row) for row in data if isinstance(row, dict)]
    return []


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return cast(dict[str, Any], data)
    if isinstance(data, list) and data:
        first = data[0]
        if isinstance(first, dict):
            return cast(dict[str, Any], first)
    return None


def _parse_timestamp(value: str) -> datetime | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def normalize_return_window_hours(raw: int | None) -> int:
    """Clamp listing return window to 48h–168h; default 48h when absent."""
    if raw is None:
        return DEFAULT_RETURN_WINDOW_HOURS
    return max(MIN_RETURN_WINDOW_HOURS, min(MAX_RETURN_WINDOW_HOURS, raw))


def compute_lane2_breakdown(
    *,
    item_ngwee: int,
    outbound_delivery_ngwee: int,
    return_transport_ngwee: int,
    restocking_fee_bps: int,
    full_item_refund: bool = False,
) -> Lane2Breakdown:
    """Itemized lane-2 refund preview — integer ngwee, matches M08-P10 lane-2 math.

    Restocking is expressed in **basis points** — the single platform-wide
    representation shared with lane-1 and dispute refunds via ``refunds/math.py``
    and ``refunds/config.py`` (key ``restocking_fee_bps``). There is no lossy
    whole-percent hop: a 1250 bps (12.5%) admin config yields exactly 12.5% here,
    identical to the dispute/lane-1 paths. Defensively clamps to the 500–1500 bps
    band so a preview can never fall outside policy.
    """
    lane2 = compute_lane2_refund(
        item_ngwee=item_ngwee,
        outbound_delivery_ngwee=outbound_delivery_ngwee,
        return_transport_ngwee=return_transport_ngwee,
        restocking_fee_bps=normalize_restocking_fee_bps(restocking_fee_bps),
        full_item_refund=full_item_refund,
    )
    return Lane2Breakdown(
        item=lane2.item_ngwee,
        outbound_delivery=lane2.outbound_delivery_ngwee,
        return_transport=lane2.return_transport_ngwee,
        restocking=lane2.restocking_fee_ngwee,
        refund_ngwee=lane2.refund_ngwee,
    )


def _load_delivered_at(service_client: ServiceRoleClient, order_id: str) -> datetime | None:
    response = (
        service_client.client.table("order_events")
        .select("created_at, to_status")
        .eq("order_id", order_id)
        .eq("to_status", "delivered")
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    rows = _rows(response)
    if not rows:
        return None
    return _parse_timestamp(str(rows[0].get("created_at") or ""))


def _within_return_window(
    delivered_at: datetime | None,
    *,
    window_hours: int,
    now: datetime | None = None,
) -> bool:
    if delivered_at is None:
        return False
    reference = now or datetime.now(tz=UTC)
    return reference - delivered_at <= timedelta(hours=window_hours)


def _load_order_item_context(
    service_client: ServiceRoleClient,
    *,
    order_item_id: str,
) -> dict[str, Any]:
    response = (
        service_client.client.table("order_items")
        .select("id, order_id, qty, unit_price_ngwee")
        .eq("id", order_item_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        raise AppError("not_found", "Order item not found", 404)
    return row


def _load_order(
    service_client: ServiceRoleClient,
    *,
    order_id: str,
) -> dict[str, Any]:
    response = (
        service_client.client.table("orders")
        .select("id, customer_id, delivery_fee_ngwee, coupon_discount_ngwee, coupon_funder, cod")
        .eq("id", order_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        raise AppError("not_found", "Order not found", 404)
    return row


def _load_listing_for_order_item(
    service_client: ServiceRoleClient,
    *,
    order_item_id: str,
) -> dict[str, Any]:
    link_response = (
        service_client.client.table("order_item_products")
        .select("listing_id")
        .eq("order_item_id", order_item_id)
        .maybe_single()
        .execute()
    )
    link = _single_row(link_response)
    if link is None or not link.get("listing_id"):
        raise AppError("not_found", "Listing not found for order item", 404)

    listing_response = (
        service_client.client.table("vendor_listings")
        .select("returnable, return_window_hours")
        .eq("id", str(link["listing_id"]))
        .maybe_single()
        .execute()
    )
    listing = _single_row(listing_response)
    if listing is None:
        raise AppError("not_found", "Listing not found for order item", 404)
    return listing


def _item_ngwee(order_item: dict[str, Any]) -> int:
    qty = int(order_item.get("qty", 0))
    unit = int(order_item.get("unit_price_ngwee", 0))
    return max(0, qty * unit)


def _net_item_ngwee(
    service_client: ServiceRoleClient,
    *,
    order: dict[str, Any],
    order_id: str,
    item_ngwee: int,
) -> int:
    """Item price less its coupon share — what the buyer actually paid for it.

    ``execute_refund`` refunds this figure, so the preview and the post-execution
    amount check must use it too (a coupon order otherwise shows more than is paid
    and trips ``refund_mismatch`` after the money has moved).
    """
    share = _coupon_share(
        service_client,
        order=order,
        order_id=order_id,
        refunded_items_ngwee=item_ngwee,
    )
    return max(0, item_ngwee - share.discount_ngwee)


def _prorated_outbound_delivery(
    service_client: ServiceRoleClient,
    *,
    order_id: str,
    order_item: dict[str, Any],
    delivery_fee_ngwee: int,
) -> int:
    response = (
        service_client.client.table("order_items")
        .select("qty, unit_price_ngwee")
        .eq("order_id", order_id)
        .execute()
    )
    items = _rows(response)
    if len(items) <= 1:
        return max(0, delivery_fee_ngwee)

    order_subtotal = 0
    for row in items:
        qty = int(row.get("qty", 0))
        unit = int(row.get("unit_price_ngwee", 0))
        order_subtotal += max(0, qty * unit)
    if order_subtotal <= 0:
        return 0

    item_subtotal = _item_ngwee(order_item)
    return (max(0, delivery_fee_ngwee) * item_subtotal) // order_subtotal


def preview_breakdown(
    service_client: ServiceRoleClient,
    *,
    order_item_id: str,
) -> dict[str, int]:
    """Itemized refund shown to the buyer before they submit — same math as create."""
    order_item = _load_order_item_context(service_client, order_item_id=order_item_id)
    order_id = str(order_item["order_id"])
    order = _load_order(service_client, order_id=order_id)
    outbound_delivery = _prorated_outbound_delivery(
        service_client,
        order_id=order_id,
        order_item=order_item,
        delivery_fee_ngwee=int(order.get("delivery_fee_ngwee", 0)),
    )
    return compute_lane2_breakdown(
        item_ngwee=_net_item_ngwee(
            service_client,
            order=order,
            order_id=order_id,
            item_ngwee=_item_ngwee(order_item),
        ),
        outbound_delivery_ngwee=outbound_delivery,
        return_transport_ngwee=0,
        restocking_fee_bps=load_restocking_fee_bps(service_client),
        full_item_refund=CHANGE_OF_MIND_FULL_ITEM_REFUND,
    ).as_dict()


def check_eligibility(
    service_client: ServiceRoleClient,
    *,
    order_item_id: str,
    customer_id: str,
    now: datetime | None = None,
) -> Lane2Eligibility:
    """Returnable listing + owner-scoped + within listing return window."""
    try:
        order_item = _load_order_item_context(service_client, order_item_id=order_item_id)
    except AppError:
        return Lane2Eligibility(eligible=False, reason="order_item_not_found")

    order = _load_order(service_client, order_id=str(order_item["order_id"]))
    if str(order.get("customer_id")) != customer_id:
        return Lane2Eligibility(eligible=False, reason="owner_mismatch")

    listing = _load_listing_for_order_item(service_client, order_item_id=order_item_id)
    if not bool(listing.get("returnable")):
        return Lane2Eligibility(eligible=False, reason="listing_not_returnable")

    window_hours = normalize_return_window_hours(
        int(listing["return_window_hours"])
        if listing.get("return_window_hours") is not None
        else None
    )
    delivered_at = _load_delivered_at(service_client, str(order_item["order_id"]))
    if not _within_return_window(delivered_at, window_hours=window_hours, now=now):
        return Lane2Eligibility(
            eligible=False,
            reason="return_window_expired" if delivered_at is not None else "order_not_delivered",
            return_window_hours=window_hours,
        )

    return Lane2Eligibility(eligible=True, return_window_hours=window_hours)


def _reject_return_without_refund(
    service_client: ServiceRoleClient, *, return_id: str, order_id: str
) -> None:
    """Close a lane-2 return whose refund never got created (best effort, never masks)."""
    try:
        rows = _rows(
            service_client.client.table("refunds")
            .select("source_key,status")
            .eq("order_id", order_id)
            .execute()
        )
        if any(
            str(r.get("source_key") or "").startswith(f"return-{return_id}")
            and str(r.get("status")) in ACTIVE_REFUND_STATUSES
            for r in rows
        ):
            return
        service_client.client.table("returns").update({"status": "rejected"}).eq(
            "id", return_id
        ).eq("status", "requested").execute()
    except Exception:  # noqa: BLE001 - never hide the original refund failure
        logger.exception(
            "could not close lane-2 return without a refund", extra={"return_id": return_id}
        )


def _insert_return(service_client: ServiceRoleClient, row: dict[str, Any]) -> Any:
    """Insert the return; two simultaneous requests for one item hit the unique index
    (one live return per item) and the loser gets a clean 409, not a server error."""
    try:
        return service_client.client.table("returns").insert(row).execute()
    except APIError as exc:
        if getattr(exc, "code", None) == "23505":
            raise AppError(
                "validation_error", "A return is already in progress for this item", 409
            ) from exc
        raise


def _create_cod_return_for_hand_refund(
    service_client: ServiceRoleClient,
    *,
    order_id: str,
    order_item_id: str,
    item_ngwee: int,
) -> Lane2ReturnRecord:
    """Change-of-mind return on a cash order: item price only, refunded by hand.

    Pilot rule: the delivery fee is not refunded when the buyer changed their mind, and
    the shop pays K0 for the return trip. No refund row, ledger leg, payout or Lenco
    call: the return waits in ``awaiting_hand_refund`` for an admin to record the
    refund sent by hand (``hand_refund.py``).
    """
    if item_ngwee <= 0:
        raise AppError("refund_amount_zero", "Computed refund amount is zero", 422)
    if not _cod_cash_collected(order_id):
        raise AppError(
            "cod_not_collected",
            "The cash for this order has not been confirmed as collected yet",
            409,
            {"order_id": order_id},
        )
    existing = (
        service_client.client.table("returns")
        .select("id, status")
        .eq("order_item_id", order_item_id)
        .in_("status", ["requested", "approved", "awaiting_hand_refund", "completed"])
        .limit(1)
        .execute()
    )
    if _rows(existing):
        raise AppError("validation_error", "A return is already in progress for this item", 409)
    breakdown = {
        "item_ngwee": item_ngwee,
        "delivery_ngwee": 0,
        "total_ngwee": item_ngwee,
    }
    inserted = _single_row(
        _insert_return(
            service_client,
            {
                "id": str(uuid.uuid4()),
                "order_item_id": order_item_id,
                "lane": 2,
                "evidence_paths": [],
                "fee_breakdown": breakdown,
                "status": "awaiting_hand_refund",
            },
        )
    )
    if inserted is None or not inserted.get("id"):
        raise AppError("return_create_failed", "Could not create the return", 500)
    return Lane2ReturnRecord(
        return_id=str(inserted["id"]),
        order_id=order_id,
        order_item_id=order_item_id,
        fee_breakdown=breakdown,
        refund=None,
    )


def create_lane2_return(
    service_client: ServiceRoleClient,
    *,
    order_item_id: str,
    customer_id: str,
    unused_declared: bool = False,
    return_transport_ngwee: int = 0,
    customer_momo: str | None = None,
    customer_rail: CustomerRail = "mtn",
) -> Lane2ReturnRecord:
    """Insert lane-2 return row and execute M08-P10 lane-2 refund.

    The refund goes only to the verified destination (the Mobile Money number that
    paid, else the SMS-confirmed phone; qa-1 #1224). ``customer_momo`` and
    ``customer_rail`` are ignored: a request can never choose where the money goes.
    """
    if not unused_declared:
        raise AppError(
            "validation_error",
            "Customer must declare the item is unused and in original condition",
            422,
            {"reason": "unused_not_declared"},
        )

    eligibility = check_eligibility(
        service_client,
        order_item_id=order_item_id,
        customer_id=customer_id,
    )
    if not eligibility.eligible:
        raise AppError(
            "return_ineligible",
            "This order item is not eligible for a change-of-mind return",
            422,
            {"reason": eligibility.reason},
        )

    order_item = _load_order_item_context(service_client, order_item_id=order_item_id)
    order_id = str(order_item["order_id"])
    order = _load_order(service_client, order_id=order_id)
    if str(order.get("customer_id")) != customer_id:
        raise AppError("not_found", "Order item not found", 404)

    item_ngwee = _item_ngwee(order_item)
    if _order_is_cod(order):
        return _create_cod_return_for_hand_refund(
            service_client,
            order_id=order_id,
            order_item_id=order_item_id,
            # What the buyer actually paid for the item (coupon share taken off),
            # the same figure the card path previews and refunds.
            item_ngwee=_net_item_ngwee(
                service_client, order=order, order_id=order_id, item_ngwee=item_ngwee
            ),
        )
    outbound_delivery = _prorated_outbound_delivery(
        service_client,
        order_id=order_id,
        order_item=order_item,
        delivery_fee_ngwee=int(order.get("delivery_fee_ngwee", 0)),
    )
    full_item_refund = CHANGE_OF_MIND_FULL_ITEM_REFUND
    if full_item_refund:
        # Pilot: the buyer's return transport is never deducted (Convergeo pays the
        # trip), whatever a caller passes.
        return_transport_ngwee = 0
    restocking_fee_bps = load_restocking_fee_bps(service_client)
    breakdown = compute_lane2_breakdown(
        item_ngwee=_net_item_ngwee(
            service_client, order=order, order_id=order_id, item_ngwee=item_ngwee
        ),
        outbound_delivery_ngwee=outbound_delivery,
        return_transport_ngwee=max(0, return_transport_ngwee),
        restocking_fee_bps=restocking_fee_bps,
        full_item_refund=full_item_refund,
    )

    if breakdown.refund_ngwee <= 0:
        raise AppError(
            "refund_amount_zero",
            "Computed lane-2 refund amount is zero",
            422,
            {"order_item_id": order_item_id},
        )

    # Payout kill switch: a lane-2 return immediately executes a customer refund.
    # Refuse after read-only validation but before ANY write (return row, ledger,
    # refund row, payout row).
    assert_customer_refund_allowed(
        surface="returns_lane2_create", details={"order_item_id": order_item_id}
    )

    # Resolve the verified destination BEFORE any write: a refusal leaves no return row.
    refund_momo, refund_rail = load_verified_refund_destination(
        service_client, order_id=order_id, customer_id=customer_id
    )

    return_id = str(uuid.uuid4())
    fee_breakdown = breakdown.as_dict()
    insert_row = {
        "id": return_id,
        "order_item_id": order_item_id,
        "lane": 2,
        "evidence_paths": [],
        "fee_breakdown": fee_breakdown,
        "status": "requested",
    }
    insert_response = _insert_return(service_client, insert_row)
    inserted = _single_row(insert_response)
    if inserted is not None and inserted.get("id"):
        return_id = str(inserted["id"])

    try:
        refund = execute_refund(
            service_client=service_client,
            order_id=order_id,
            lane=2,
            return_transport_ngwee=breakdown.return_transport,
            customer_rail=refund_rail,
            customer_momo=refund_momo,
            idempotency_key=f"return-{return_id}",
            # Scope the refund to the single returned item (and its prorated outbound
            # delivery) instead of the whole order, matching the previewed breakdown.
            item_ngwee_override=item_ngwee,
            delivery_fee_ngwee_override=outbound_delivery,
            full_item_refund=full_item_refund,
        )
    except Exception:
        # A return left 'requested' with no refund behind it would hold the shop's earnings
        # and block the buyer from asking again. Close it; a refund that did get created
        # keeps the return (the refund owns the money).
        _reject_return_without_refund(service_client, return_id=return_id, order_id=order_id)
        raise

    if refund.amount_ngwee != breakdown.refund_ngwee:
        raise AppError(
            "refund_mismatch",
            "Executed lane-2 refund does not match preview breakdown",
            500,
            {
                "expected_ngwee": breakdown.refund_ngwee,
                "actual_ngwee": refund.amount_ngwee,
            },
        )

    return Lane2ReturnRecord(
        return_id=return_id,
        order_id=order_id,
        order_item_id=order_item_id,
        fee_breakdown=fee_breakdown,
        refund=refund,
    )
