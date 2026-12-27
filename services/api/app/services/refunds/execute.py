"""Refund execution — idempotent, template-only ledger writes."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal, Protocol, cast

from app.errors import AppError
from app.services.commissions.engine import commission_for_refunded_item
from app.services.coupons.rules import refund_discount_share_ngwee
from app.services.escrow.order_money_gate import (
    OrderMoneyGateError,
    decide_refund_phase_under_gate,
)
from app.services.escrow.release_accounting import (
    ReleaseAccountingError,
    delivery_revenue_held_ngwee,
    summarize_order_release_ledger,
)
from app.services.ledger.engine import post_transaction
from app.services.ledger.templates import LedgerTemplate
from app.services.offers.returns_guard import assert_service_booking_not_consumed
from app.services.payouts.gate import (
    REFUND_UNAVAILABLE_PAYOUTS_DISABLED,
    assert_customer_refund_allowed,
    payouts_enabled,
)
from app.services.refunds.clawback import clawback_outstanding_from_payable_balance
from app.services.refunds.config import load_restocking_fee_bps
from app.services.refunds.constants import ACTIVE_REFUND_STATUSES, AWAITING_PROVIDER_STATUSES
from app.services.refunds.math import (
    Lane1RefundAmount,
    Lane2RefundBreakdown,
    compute_lane1_refund,
    compute_lane2_refund,
)
from app.services.refunds.payout_port import CustomerRail, initiate_customer_refund_payout
from app.services.refunds.state import mark_refund_awaiting_payout
from postgrest.exceptions import APIError

Lane = Literal[1, 2]
# Postgres unique_violation SQLSTATE — raised when the source_key partial unique
# index rejects a concurrent/retried second insert for the same caller key.
_UNIQUE_VIOLATION = "23505"


logger = logging.getLogger(__name__)


def _stable_ledger_key_base(idempotency_key: str | None, order_id: str) -> str:
    """Stable idempotency base shared by ledger keys + payout reference + source_key.

    Derived from the caller's idempotency_key so a retry collapses to one ledger
    posting and one payout. Falls back to the order id for whole-order
    dispute/admin refunds (one active refund per that fallback key), never to the
    per-call refund_id.
    """
    return idempotency_key if idempotency_key else f"refund-order-{order_id}"


def _refund_source_key(idempotency_key: str | None, order_id: str) -> str:
    """Durable refund identity column — one active refund per source_key (0063)."""
    return _stable_ledger_key_base(idempotency_key, order_id)


class RefundPhase(StrEnum):
    PRE_RELEASE = "pre_release"
    POST_RELEASE = "post_release"


class ServiceRoleClient(Protocol):
    client: Any


@dataclass(frozen=True, slots=True)
class RefundExecutionResult:
    refund_id: str
    order_id: str
    lane: Lane
    phase: RefundPhase
    amount_ngwee: int
    payout_id: str
    lenco_reference: str
    ledger_transaction_ids: tuple[str, ...]
    breakdown: dict[str, Any]
    created: bool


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


def _order_item_total_ngwee(service_client: ServiceRoleClient, order_id: str) -> int:
    response = (
        service_client.client.table("order_items")
        .select("qty, unit_price_ngwee")
        .eq("order_id", order_id)
        .execute()
    )
    total = 0
    for row in _rows(response):
        qty = row.get("qty", 0)
        unit = row.get("unit_price_ngwee", 0)
        if isinstance(qty, int) and isinstance(unit, int):
            total += qty * unit
    return total


def _fetch_order(service_client: ServiceRoleClient, order_id: str) -> dict[str, Any]:
    response = (
        service_client.client.table("orders")
        .select(
            "id, vendor_id, delivery_fee_ngwee, status, cod, coupon_discount_ngwee, coupon_funder, "
            "commission_snapshot"
        )
        .eq("id", order_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        raise AppError("order_not_found", "Order not found", 404)
    return row


def _order_is_cod(order: dict[str, Any]) -> bool:
    raw = order.get("cod")
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        return raw.lower() in {"t", "true", "1"}
    return bool(raw)


def _cod_cash_collected(order_id: str) -> bool:
    """True when platform has booked COD_COLLECTED for this order."""
    from app.services.orders.audit import run_sql_script, sql_literal
    from app.services.payments.cod import collection_idempotency_key

    key_sql = sql_literal(collection_idempotency_key(order_id))
    result = run_sql_script(
        f"""
SELECT id::text
FROM public.ledger_transactions
WHERE idempotency_key = {key_sql}
LIMIT 1;
"""
    )
    return bool(result.ok and result.rows)


def _latest_refund_row(
    service_client: ServiceRoleClient,
    *,
    source_key: str,
) -> dict[str, Any] | None:
    """Newest refund row for this caller key in ANY status (incl. ``failed``)."""
    response = (
        service_client.client.table("refunds")
        .select("*")
        .eq("source_key", source_key)
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    rows = _rows(response)
    return rows[0] if rows else None


def _find_existing_refund(
    service_client: ServiceRoleClient,
    *,
    source_key: str,
) -> dict[str, Any] | None:
    """Return the active/settled refund for this caller key, if any.

    Lookup is by ``source_key`` (not order_id) so a second item return on the
    same order can create its own refund. Retries with the same key collapse.
    """
    row = _latest_refund_row(service_client, source_key=source_key)
    if row is not None and row.get("status") in ACTIVE_REFUND_STATUSES:
        return row
    return None


def _refuse_if_key_belongs_to_other_order(
    service_client: ServiceRoleClient,
    *,
    source_key: str,
    order_id: str,
) -> None:
    """A caller-supplied key must not replay (and report success for) another order's refund."""
    latest = _latest_refund_row(service_client, source_key=source_key)
    if latest is not None and str(latest.get("order_id") or "") != str(order_id):
        raise AppError(
            "refund_key_belongs_to_other_order",
            "This idempotency key was already used for a different order",
            409,
            {"order_id": order_id},
        )


def _refuse_if_previous_attempt_failed(
    service_client: ServiceRoleClient,
    *,
    source_key: str,
    order_id: str,
) -> None:
    """Refuse to re-drive a key whose latest refund definitively failed.

    A failed refund already had its ledger legs reversed, but the ledger keys
    (``{source_key}-ledger`` / ``-clawback``) and the ``rfd-*`` payout reference
    derive from the key, so a re-run would post nothing and re-link the old held
    payout: the customer stays unpaid while the caller sees success (and a dispute
    could close), and releasing the old hold later would pay twice. Fail loudly;
    ops re-execute with a NEW idempotency key after resolving the old payout.
    """
    latest = _latest_refund_row(service_client, source_key=source_key)
    if latest is not None and str(latest.get("status") or "") == "failed":
        raise AppError(
            "refund_previous_failed_use_new_key",
            "The previous refund attempt for this key failed; confirm in Lenco that no "
            "payout was sent for it, then re-run the refund with a new idempotency key",
            409,
            {"order_id": order_id, "refund_id": str(latest.get("id") or "")},
        )


def _is_pure_replay(existing: dict[str, Any] | None) -> bool:
    """True when a retry would only return an existing refund and write nothing."""
    if existing is None:
        return False
    status = str(existing.get("status") or "")
    return status == "completed" or status in AWAITING_PROVIDER_STATUSES


def ensure_refund_allowed(
    service_client: ServiceRoleClient,
    *,
    order_id: str,
    idempotency_key: str | None,
    surface: str,
    code: str = REFUND_UNAVAILABLE_PAYOUTS_DISABLED,
) -> None:
    """Payout-gate pre-check for refund callers — run BEFORE any write.

    With payouts enabled this is a no-op. With payouts disabled it refuses, except
    for a pure idempotent replay of a refund that already exists in a completed /
    awaiting-provider state (those return the stored result and write nothing), so
    retry semantics are unchanged. A ``processing``/``pending`` resume would post
    ledger legs or create the payout row, so it is refused like a new refund.
    """
    if payouts_enabled():
        return
    source_key = _refund_source_key(idempotency_key, order_id)
    if _is_pure_replay(_find_existing_refund(service_client, source_key=source_key)):
        return
    assert_customer_refund_allowed(code=code, surface=surface, details={"order_id": order_id})


def _result_from_existing(row: dict[str, Any]) -> RefundExecutionResult:
    payout_ref = row.get("payout_ref")
    raw_breakdown = row.get("breakdown")
    breakdown: dict[str, Any] = raw_breakdown if isinstance(raw_breakdown, dict) else {}
    phase_raw = breakdown.get("phase", RefundPhase.PRE_RELEASE.value)
    try:
        phase = RefundPhase(str(phase_raw))
    except ValueError:
        phase = RefundPhase.PRE_RELEASE
    ledger_ids = breakdown.get("ledger_transaction_ids", [])
    if not isinstance(ledger_ids, list):
        ledger_ids = []
    return RefundExecutionResult(
        refund_id=str(row["id"]),
        order_id=str(row["order_id"]),
        lane=cast(Lane, row["lane"]),
        phase=phase,
        amount_ngwee=int(row["amount_ngwee"]),
        payout_id=str(payout_ref) if payout_ref else "",
        lenco_reference=str(breakdown.get("lenco_reference", "")),
        ledger_transaction_ids=tuple(str(x) for x in ledger_ids),
        breakdown=breakdown,
        created=False,
    )


def _lane1_breakdown(amount: Lane1RefundAmount, phase: RefundPhase) -> dict[str, Any]:
    return {
        "lane": 1,
        "phase": phase.value,
        "item_ngwee": amount.item_ngwee,
        "delivery_fee_ngwee": amount.delivery_fee_ngwee,
        "refund_ngwee": amount.refund_ngwee,
    }


def _lane2_breakdown(amount: Lane2RefundBreakdown, phase: RefundPhase) -> dict[str, Any]:
    return {
        "lane": 2,
        "phase": phase.value,
        "item_ngwee": amount.item_ngwee,
        "outbound_delivery_ngwee": amount.outbound_delivery_ngwee,
        "return_transport_ngwee": amount.return_transport_ngwee,
        "restocking_fee_bps": amount.restocking_fee_bps,
        "restocking_fee_ngwee": amount.restocking_fee_ngwee,
        "vendor_retained_ngwee": amount.vendor_retained_ngwee,
        "refund_ngwee": amount.refund_ngwee,
        "escrow_release_ngwee": amount.escrow_release_ngwee,
    }


def _post_pre_release_ledger(
    *,
    lane: Lane,
    refund_id: str,
    ledger_key_base: str,
    order_id: str,
    vendor_id: str,
    lane1: Lane1RefundAmount | None,
    lane2: Lane2RefundBreakdown | None,
    promo_return_ngwee: int = 0,
) -> tuple[str, ...]:
    txn_ids: list[str] = []
    if lane == 1:
        assert lane1 is not None
        posted = post_transaction(
            idempotency_key=f"{ledger_key_base}-ledger",
            template=LedgerTemplate.REFUND_LANE1,
            order_id=order_id,
            refund_id=refund_id,
            refund_ngwee=lane1.refund_ngwee,
            promo_return_ngwee=promo_return_ngwee,
        )
        txn_ids.append(posted.id)
    else:
        assert lane2 is not None
        posted = post_transaction(
            idempotency_key=f"{ledger_key_base}-ledger",
            template=LedgerTemplate.REFUND_LANE2,
            order_id=order_id,
            refund_id=refund_id,
            escrow_release_ngwee=lane2.escrow_release_ngwee,
            refund_to_customer_ngwee=lane2.refund_ngwee,
            vendor_retained_ngwee=lane2.vendor_retained_ngwee,
            restocking_fee_ngwee=lane2.restocking_fee_ngwee,
            vendor_id=vendor_id,
            promo_return_ngwee=promo_return_ngwee,
        )
        txn_ids.append(posted.id)
    return tuple(txn_ids)


def _post_post_release_clawback(
    *,
    refund_id: str,
    ledger_key_base: str,
    order_id: str,
    vendor_id: str,
    clawback_ngwee: int,
    refunded_delivery_fee_ngwee: int = 0,
    promo_return_ngwee: int = 0,
    commission_return_ngwee: int = 0,
) -> str:
    # The delivery fee went to delivery_revenue at release (never to the vendor):
    # refund it from there, and claw only the rest back from the vendor. Orders
    # released before that capture existed paid the fee to the vendor, so the
    # whole amount is still clawed from vendor_payable for them.
    platform_fee_ngwee = 0
    if refunded_delivery_fee_ngwee > 0:
        try:
            held = delivery_revenue_held_ngwee(order_id)
        except ReleaseAccountingError as exc:
            raise AppError(
                "refund_ledger_lookup_failed",
                "Could not read the order's delivery revenue; retry the refund",
                503,
                {"order_id": order_id},
            ) from exc
        platform_fee_ngwee = min(refunded_delivery_fee_ngwee, held, clawback_ngwee)
    posted = post_transaction(
        idempotency_key=f"{ledger_key_base}-clawback",
        template=LedgerTemplate.CLAWBACK,
        order_id=order_id,
        refund_id=refund_id,
        clawback_ngwee=clawback_ngwee,
        vendor_id=vendor_id,
        delivery_fee_ngwee=platform_fee_ngwee,
        promo_return_ngwee=promo_return_ngwee,
        commission_return_ngwee=max(0, min(commission_return_ngwee, clawback_ngwee)),
    )
    return posted.id


def _commission_still_returnable(service_client: ServiceRoleClient, order_id: str) -> int:
    """Commission captured at release minus what earlier refunds already gave back."""
    try:
        captured = summarize_order_release_ledger(order_id).commission_captured_ngwee
    except ReleaseAccountingError as exc:
        raise AppError(
            "refund_ledger_lookup_failed",
            "Could not read the order's captured commission; retry the refund",
            503,
            {"order_id": order_id},
        ) from exc
    response = (
        service_client.client.table("refunds")
        .select("status, breakdown")
        .eq("order_id", order_id)
        .execute()
    )
    returned = 0
    for row in _rows(response):
        if row.get("status") not in ACTIVE_REFUND_STATUSES:
            continue
        breakdown = row.get("breakdown")
        if isinstance(breakdown, dict):
            returned += _stored_commission_return(breakdown)
    return max(0, captured - returned)


def _stored_commission_return(breakdown: Mapping[str, Any]) -> int:
    raw = breakdown.get("commission_return_ngwee")
    return raw if isinstance(raw, int) and raw > 0 else 0


@dataclass(frozen=True, slots=True)
class CouponRefundShare:
    """Coupon discount attached to the refunded slice of an order."""

    discount_ngwee: int = 0
    funder: str | None = None

    @property
    def promo_return_ngwee(self) -> int:
        """Platform-funded share goes back to marketing_expense (vendor-funded: 0)."""
        return self.discount_ngwee if self.funder == "platform" else 0


def _coupon_returned_so_far(service_client: ServiceRoleClient, order_id: str) -> int:
    response = (
        service_client.client.table("refunds")
        .select("status, breakdown")
        .eq("order_id", order_id)
        .execute()
    )
    total = 0
    for row in _rows(response):
        if row.get("status") not in ACTIVE_REFUND_STATUSES:
            continue
        breakdown = row.get("breakdown")
        if isinstance(breakdown, dict):
            value = breakdown.get("coupon_discount_ngwee")
            if isinstance(value, int) and value > 0:
                total += value
    return total


def _coupon_share(
    service_client: ServiceRoleClient,
    *,
    order: dict[str, Any],
    order_id: str,
    refunded_items_ngwee: int,
) -> CouponRefundShare:
    """Proportional coupon share for this refund (customer gets back what they paid)."""
    raw = order.get("coupon_discount_ngwee")
    discount = raw if isinstance(raw, int) and not isinstance(raw, bool) else 0
    if discount <= 0:
        return CouponRefundShare()
    share = refund_discount_share_ngwee(
        order_discount_ngwee=discount,
        order_items_ngwee=_order_item_total_ngwee(service_client, order_id),
        refunded_items_ngwee=refunded_items_ngwee,
        already_returned_ngwee=_coupon_returned_so_far(service_client, order_id),
    )
    funder = order.get("coupon_funder")
    return CouponRefundShare(
        discount_ngwee=share, funder=str(funder) if isinstance(funder, str) else None
    )


def _compute_lane_amounts(
    *,
    service_client: ServiceRoleClient,
    order: dict[str, Any],
    order_id: str,
    lane: Lane,
    return_transport_ngwee: int,
    item_ngwee_override: int | None = None,
    delivery_fee_ngwee_override: int | None = None,
    coupon_share: CouponRefundShare | None = None,
    full_item_refund: bool = False,
) -> tuple[int, Lane1RefundAmount | None, Lane2RefundBreakdown | None]:
    delivery_fee = (
        delivery_fee_ngwee_override
        if delivery_fee_ngwee_override is not None
        else int(order.get("delivery_fee_ngwee", 0))
    )
    item_total = (
        item_ngwee_override
        if item_ngwee_override is not None
        else _order_item_total_ngwee(service_client, order_id)
    )
    # The customer paid items − coupon share; refund what they paid.
    if coupon_share is not None and coupon_share.discount_ngwee > 0:
        item_total = max(0, item_total - coupon_share.discount_ngwee)
    if lane == 1:
        lane1 = compute_lane1_refund(item_ngwee=item_total, delivery_fee_ngwee=delivery_fee)
        return lane1.refund_ngwee, lane1, None
    restocking_bps = load_restocking_fee_bps(service_client)
    lane2 = compute_lane2_refund(
        item_ngwee=item_total,
        outbound_delivery_ngwee=delivery_fee,
        return_transport_ngwee=return_transport_ngwee,
        restocking_fee_bps=restocking_bps,
        full_item_refund=full_item_refund,
    )
    return lane2.refund_ngwee, None, lane2


_NON_COUNTING_REFUND_STATUSES = frozenset({"failed", "cancelled"})


def _refunded_total_ngwee(service_client: ServiceRoleClient, order_id: str) -> int:
    """Cash + platform promo already committed to refunds on this order (integer ngwee).

    Every refund row that is not ``failed``/``cancelled`` counts: a pending,
    processing, awaiting-payout or completed refund has (or will have) drained
    money for this order.
    """
    response = (
        service_client.client.table("refunds")
        .select("status, amount_ngwee, breakdown")
        .eq("order_id", order_id)
        .execute()
    )
    total = 0
    for row in _rows(response):
        if str(row.get("status") or "") in _NON_COUNTING_REFUND_STATUSES:
            continue
        row_breakdown = row.get("breakdown")
        if isinstance(row_breakdown, dict) and row_breakdown.get("funds_source") == "suspense":
            # Paid out of parked late cash, not this order's escrow: it neither
            # consumes nor relates to what the order's own payment may refund.
            continue
        amount = row.get("amount_ngwee")
        if isinstance(amount, int) and not isinstance(amount, bool) and amount > 0:
            total += amount
        breakdown = row.get("breakdown")
        if isinstance(breakdown, dict):
            promo = breakdown.get("promo_return_ngwee")
            if isinstance(promo, int) and not isinstance(promo, bool) and promo > 0:
                total += promo
    return total


def _hand_refunded_ngwee(service_client: ServiceRoleClient, order_id: str) -> int:
    """Refunds an admin sent by hand on a cash order (they drew on the same cash)."""
    response = (
        service_client.client.table("return_hand_refunds")
        .select("amount_ngwee")
        .eq("order_id", order_id)
        .execute()
    )
    total = 0
    for row in _rows(response):
        amount = row.get("amount_ngwee")
        if isinstance(amount, int) and not isinstance(amount, bool) and amount > 0:
            total += amount
    return total


def _paid_ceiling_ngwee(
    service_client: ServiceRoleClient, *, order: dict[str, Any], order_id: str
) -> int:
    """Most money refunds on this order may ever return (what was paid for it).

    Source: ledger money collected for the order (same ``charge_received`` /
    ``escrow_hold`` / ``coupon_funding`` legs the PRE_RELEASE escrow cap trusts).
    When the charge is booked only against the checkout group (no order-linked
    legs), fall back to the order's own items + delivery fee.
    """
    summary = summarize_order_release_ledger(order_id)
    if summary.charge_received_ngwee > 0:
        return summary.charge_received_ngwee
    delivery = order.get("delivery_fee_ngwee")
    delivery_ngwee = delivery if isinstance(delivery, int) and not isinstance(delivery, bool) else 0
    return _order_item_total_ngwee(service_client, order_id) + delivery_ngwee


def _wait_for_order_money_lock(order_id: str) -> None:
    """Wait for any in-flight hand refund on this cash order to commit (fail closed).

    A hand refund checks the cumulative cap and writes its record in one transaction under
    the per-order lock. Taking and dropping that lock here, after our own refund row is
    visible, guarantees one of the two sees the other: either the hand refund already
    counted our row, or we count its committed record in the re-check that follows.
    """
    from app.services.ledger.engine import _sql_uuid
    from app.services.orders.audit import order_row_share_lock_sql, run_sql_script

    order_sql = _sql_uuid(order_id, "order_id")
    result = run_sql_script(
        f"""
BEGIN;
{order_row_share_lock_sql(order_sql)}
SELECT pg_advisory_xact_lock(hashtext('order_escrow:' || {order_sql}::text));
COMMIT;
"""
    )
    if not result.ok:
        raise AppError(
            "refund_cap_lock_failed",
            "Could not confirm the refund cap against a hand refund; nothing was refunded",
            503,
            {"order_id": order_id},
        )


def _assert_within_paid_cap(
    service_client: ServiceRoleClient,
    *,
    order: dict[str, Any],
    order_id: str,
    new_refund_ngwee: int,
    new_promo_return_ngwee: int,
) -> None:
    """Reject a refund that would push cumulative refunds above what was paid.

    Applies to BOTH phases (migration 0065 dropped the one-refund-per-order unique
    index, so distinct source keys on one order are legal and must be bounded here).
    ``new_*`` are 0 when re-verifying after our own row was inserted.
    """
    refunded = _refunded_total_ngwee(service_client, order_id)
    if _order_is_cod(order):
        # A cash order can also have been refunded by hand: count that too.
        refunded += _hand_refunded_ngwee(service_client, order_id)
    ceiling = _paid_ceiling_ngwee(service_client, order=order, order_id=order_id)
    requested = new_refund_ngwee + new_promo_return_ngwee
    if refunded + requested > ceiling:
        raise AppError(
            "refund_exceeds_paid",
            "Refund would exceed the amount paid for this order",
            409,
            {
                "order_id": order_id,
                "requested_ngwee": requested,
                "already_refunded_ngwee": refunded,
                "paid_ngwee": ceiling,
            },
        )


def _complete_refund_money_path(
    *,
    service_client: ServiceRoleClient,
    refund_id: str,
    order_id: str,
    vendor_id: str,
    lane: Lane,
    phase: RefundPhase,
    refund_amount: int,
    breakdown: dict[str, Any],
    ledger_key_base: str,
    lane1: Lane1RefundAmount | None,
    lane2: Lane2RefundBreakdown | None,
    customer_rail: CustomerRail,
    customer_momo: str,
    created: bool,
) -> RefundExecutionResult:
    """Post ledger + queue customer payout; refund completes when Lenco confirms delivery."""
    ledger_ids: list[str] = []
    promo_raw = breakdown.get("promo_return_ngwee")
    promo_return = promo_raw if isinstance(promo_raw, int) and promo_raw > 0 else 0
    if breakdown.get("funds_source") == "suspense":
        # Late collection parked in suspense: pay it back from there, never from escrow.
        posted = post_transaction(
            idempotency_key=f"{ledger_key_base}-ledger",
            template=LedgerTemplate.LATE_COLLECTION_REFUND,
            order_id=order_id,
            refund_id=refund_id,
            refund_ngwee=refund_amount,
        )
        ledger_ids.append(posted.id)
    elif phase == RefundPhase.PRE_RELEASE:
        ledger_ids.extend(
            _post_pre_release_ledger(
                lane=lane,
                refund_id=refund_id,
                ledger_key_base=ledger_key_base,
                order_id=order_id,
                vendor_id=vendor_id,
                lane1=lane1,
                lane2=lane2,
                promo_return_ngwee=promo_return,
            )
        )
    else:
        ledger_ids.append(
            _post_post_release_clawback(
                refund_id=refund_id,
                ledger_key_base=ledger_key_base,
                order_id=order_id,
                vendor_id=vendor_id,
                clawback_ngwee=refund_amount,
                refunded_delivery_fee_ngwee=(
                    lane1.delivery_fee_ngwee if lane == 1 and lane1 is not None else 0
                ),
                promo_return_ngwee=promo_return,
                commission_return_ngwee=_stored_commission_return(breakdown),
            )
        )

    payout = initiate_customer_refund_payout(
        service_client=service_client,
        refund_id=refund_id,
        reference_key=ledger_key_base,
        vendor_id=vendor_id,
        amount_ngwee=refund_amount,
        rail=customer_rail,
        customer_momo=customer_momo,
    )

    breakdown["ledger_transaction_ids"] = ledger_ids
    breakdown["lenco_reference"] = payout.lenco_reference
    breakdown["phase"] = phase.value

    mark_refund_awaiting_payout(
        service_client,
        refund_id=refund_id,
        payout_ref=payout.payout_id,
        breakdown=breakdown,
    )

    return RefundExecutionResult(
        refund_id=refund_id,
        order_id=order_id,
        lane=lane,
        phase=phase,
        amount_ngwee=refund_amount,
        payout_id=payout.payout_id,
        lenco_reference=payout.lenco_reference,
        ledger_transaction_ids=tuple(ledger_ids),
        breakdown=breakdown,
        created=created,
    )


def _mark_refund_failed_for_cap(
    service_client: ServiceRoleClient, *, refund_id: str, breakdown: dict[str, Any]
) -> None:
    """Best-effort ``failed`` marking for a refund the cap rejected.

    If this write errors the row stays ``processing``; that is safe because a
    same-key retry resumes through ``_resume_processing_refund``, which re-checks the
    cap before doing anything. The caller still raises the original cap error.
    """
    failed_breakdown = dict(breakdown)
    failed_breakdown["rejected_reason"] = "refund_exceeds_paid"
    try:
        service_client.client.table("refunds").update(
            {"status": "failed", "breakdown": failed_breakdown}
        ).eq("id", refund_id).execute()
    except Exception:
        logger.exception("could not mark capped refund %s failed", refund_id)


def _resume_processing_refund(
    *,
    service_client: ServiceRoleClient,
    existing: dict[str, Any],
    return_transport_ngwee: int,
    customer_rail: CustomerRail,
    customer_momo: str,
) -> RefundExecutionResult:
    """Finish a refund stuck in processing after a mid-flight crash.

    Ledger posts use stable idempotency keys; customer payout looks up the existing
    ``rfd-*`` row by reference before insert — safe to re-enter.
    """
    order_id = str(existing["order_id"])
    refund_id = str(existing["id"])
    lane = cast(Lane, int(existing["lane"]))
    order = _fetch_order(service_client, order_id)
    vendor_id = str(order["vendor_id"])

    raw_breakdown = existing.get("breakdown")
    breakdown: dict[str, Any] = dict(raw_breakdown) if isinstance(raw_breakdown, dict) else {}
    phase_raw = breakdown.get("phase", RefundPhase.PRE_RELEASE.value)
    try:
        phase = RefundPhase(str(phase_raw))
    except ValueError:
        phase = RefundPhase.PRE_RELEASE

    idempotency_key = breakdown.get("idempotency_key")
    key = str(idempotency_key) if isinstance(idempotency_key, str) else None
    ledger_key_base = _stable_ledger_key_base(key, order_id)

    item_override = breakdown.get("item_ngwee_override")
    delivery_override = breakdown.get("delivery_fee_ngwee_override")
    stored_share = breakdown.get("coupon_discount_ngwee")
    stored_funder = breakdown.get("coupon_funder")
    resume_share = CouponRefundShare(
        discount_ngwee=stored_share if isinstance(stored_share, int) else 0,
        funder=stored_funder if isinstance(stored_funder, str) else None,
    )
    refund_amount, lane1, lane2 = _compute_lane_amounts(
        service_client=service_client,
        order=order,
        order_id=order_id,
        lane=lane,
        return_transport_ngwee=return_transport_ngwee,
        item_ngwee_override=int(item_override) if isinstance(item_override, int) else None,
        delivery_fee_ngwee_override=(
            int(delivery_override) if isinstance(delivery_override, int) else None
        ),
        coupon_share=resume_share,
        full_item_refund=breakdown.get("full_item_refund") is True,
    )
    stored_amount = int(existing.get("amount_ngwee") or 0)
    if stored_amount > 0:
        refund_amount = stored_amount

    # A row left in processing may be one the cap already rejected (the failed
    # marking can itself fail). Re-check before any ledger leg or payout. The row
    # counts itself, so pass 0 new money, exactly like the post-insert check.
    # Refunds paid from parked late cash never draw on the order's own payment.
    if breakdown.get("funds_source") != "suspense":
        try:
            _assert_within_paid_cap(
                service_client,
                order=order,
                order_id=order_id,
                new_refund_ngwee=0,
                new_promo_return_ngwee=0,
            )
        except AppError:
            _mark_refund_failed_for_cap(service_client, refund_id=refund_id, breakdown=breakdown)
            raise

    return _complete_refund_money_path(
        service_client=service_client,
        refund_id=refund_id,
        order_id=order_id,
        vendor_id=vendor_id,
        lane=lane,
        phase=phase,
        refund_amount=refund_amount,
        breakdown=breakdown,
        ledger_key_base=ledger_key_base,
        lane1=lane1,
        lane2=lane2,
        customer_rail=customer_rail,
        customer_momo=customer_momo,
        created=False,
    )


def _insert_and_complete_suspense_refund(
    *,
    service_client: ServiceRoleClient,
    order_id: str,
    vendor_id: str,
    source_key: str,
    refund_amount: int,
    lane1: Lane1RefundAmount,
    breakdown: dict[str, Any],
    return_transport_ngwee: int,
    customer_rail: CustomerRail,
    customer_momo: str,
) -> RefundExecutionResult:
    refund_id = str(uuid.uuid4())
    insert_row = {
        "id": refund_id,
        "order_id": order_id,
        "source_key": source_key,
        "lane": 1,
        "breakdown": breakdown,
        "amount_ngwee": refund_amount,
        "status": "processing",
    }
    try:
        insert_response = service_client.client.table("refunds").insert(insert_row).execute()
    except APIError as exc:
        if getattr(exc, "code", None) != _UNIQUE_VIOLATION:
            raise
        raced = _find_existing_refund(service_client, source_key=source_key)
        if raced is None:
            raise
        if str(raced.get("status") or "") in {"processing", "pending"}:
            return _resume_processing_refund(
                service_client=service_client,
                existing=raced,
                return_transport_ngwee=return_transport_ngwee,
                customer_rail=customer_rail,
                customer_momo=customer_momo,
            )
        return _result_from_existing(raced)
    inserted = _single_row(insert_response)
    if inserted is not None:
        refund_id = str(inserted.get("id", refund_id))
    return _complete_refund_money_path(
        service_client=service_client,
        refund_id=refund_id,
        order_id=order_id,
        vendor_id=vendor_id,
        lane=1,
        phase=RefundPhase.PRE_RELEASE,
        refund_amount=refund_amount,
        breakdown=breakdown,
        ledger_key_base=source_key,
        lane1=lane1,
        lane2=None,
        customer_rail=customer_rail,
        customer_momo=customer_momo,
        created=True,
    )


def _order_advance_recovered(order_id: str) -> bool:
    summary = summarize_order_release_ledger(order_id)
    return summary.advance_recovered_ngwee > 0


COD_REFUND_BY_HAND = "cod_refund_by_hand"


def assert_refund_not_by_hand(service_client: ServiceRoleClient, order_id: str) -> None:
    """Refuse an automatic refund on a cash order before anything else is looked up."""
    if _order_is_cod_by_id(service_client, order_id):
        raise AppError(
            COD_REFUND_BY_HAND,
            "Cash orders are refunded by hand, never automatically",
            409,
            {"order_id": order_id},
        )


def _order_is_cod_by_id(service_client: ServiceRoleClient, order_id: str) -> bool:
    rows = (
        service_client.client.table("orders")
        .select("cod")
        .eq("id", order_id)
        .limit(1)
        .execute()
        .data
    )
    return bool(rows) and _order_is_cod(rows[0])


def _return_or_resume_same_key(
    service_client: ServiceRoleClient,
    *,
    row: dict[str, Any],
    return_transport_ngwee: int,
    customer_rail: CustomerRail,
    customer_momo: str,
) -> RefundExecutionResult:
    """Another call with our source_key got there first: return or resume its refund."""
    status = str(row.get("status") or "")
    if status == "completed" or status in AWAITING_PROVIDER_STATUSES:
        return _result_from_existing(row)
    if status in {"processing", "pending"}:
        return _resume_processing_refund(
            service_client=service_client,
            existing=row,
            return_transport_ngwee=return_transport_ngwee,
            customer_rail=customer_rail,
            customer_momo=customer_momo,
        )
    return _result_from_existing(row)


def execute_refund(
    *,
    service_client: ServiceRoleClient,
    order_id: str,
    lane: Lane,
    return_transport_ngwee: int = 0,
    customer_rail: CustomerRail = "mtn",
    customer_momo: str,
    dispute_id: str | None = None,
    idempotency_key: str | None = None,
    item_ngwee_override: int | None = None,
    delivery_fee_ngwee_override: int | None = None,
    ignore_coupon_share: bool = False,
    from_suspense: bool = False,
    override_service_booking_block: bool = False,
    override_actor: str | None = None,
    full_item_refund: bool = False,
    commission_listing_id: str | None = None,
) -> RefundExecutionResult:
    """Execute or return an existing refund for a caller source_key (double-execution guarded).

    By default the refund is order-scoped (all order items + full delivery), which is
    correct for a whole-order dispute/admin refund. Per-item return callers (returns
    lane 1/2) pass ``item_ngwee_override`` / ``delivery_fee_ngwee_override`` so the
    refund covers only the returned item — matching the amount previewed to the
    customer. Without these overrides a single-item return on a multi-order-item order
    would over-refund every item the customer keeps.

    Dedup is by ``source_key`` (from ``idempotency_key``, else ``refund-order-{order_id}``)
    so distinct item returns on the same order each get their own refund row/payout.
    """
    source_key = _refund_source_key(idempotency_key, order_id)
    if source_key.startswith("return-") and _order_is_cod_by_id(service_client, order_id):
        # Backstop: a return on a cash order is only ever hand-refunded (never Lenco).
        raise AppError(
            code="cod_return_manual_review",
            message="Returns on cash orders are refunded by hand, never automatically",
            http_status=409,
        )
    _refuse_if_key_belongs_to_other_order(service_client, source_key=source_key, order_id=order_id)
    existing = _find_existing_refund(service_client, source_key=source_key)
    if existing is not None:
        status = str(existing.get("status") or "")
        if status == "completed":
            return _result_from_existing(existing)
        if status in AWAITING_PROVIDER_STATUSES:
            return _result_from_existing(existing)
    if existing is None:
        _refuse_if_previous_attempt_failed(service_client, source_key=source_key, order_id=order_id)
    # Customer/vendor self-service refunds wait for the set order; an admin or a
    # resolved dispute (override) is let through, audit-logged.
    assert_service_booking_not_consumed(
        service_client,
        order_id,
        allow_override=override_service_booking_block,
        actor=override_actor,
        reason=f"refund lane {lane} dispute {dispute_id}" if dispute_id else f"refund lane {lane}",
    )
    # Payout kill switch backstop (every caller): nothing below may write ledger
    # legs, a refund row or a customer payout row while payouts are disabled.
    assert_customer_refund_allowed(surface="execute_refund", details={"order_id": order_id})
    if existing is not None:
        status = str(existing.get("status") or "")
        if status in {"processing", "pending"}:
            return _resume_processing_refund(
                service_client=service_client,
                existing=existing,
                return_transport_ngwee=return_transport_ngwee,
                customer_rail=customer_rail,
                customer_momo=customer_momo,
            )
        return _result_from_existing(existing)

    order = _fetch_order(service_client, order_id)
    vendor_id = str(order["vendor_id"])

    # Uncollected COD has only a receivable open — never MoMo-refund cash we never held.
    if _order_is_cod(order) and not _cod_cash_collected(order_id):
        raise AppError(
            "cod_not_collected",
            "COD refunds require confirmed cash collection first",
            409,
            {"order_id": order_id},
        )
    # Collected cash is refunded by hand only (#1600). ``from_suspense`` pays back Mobile
    # Money that really arrived late, so it is not cash and may go back automatically.
    if _order_is_cod(order) and not from_suspense:
        raise AppError(
            COD_REFUND_BY_HAND,
            "Cash orders are refunded by hand, never automatically",
            409,
            {"order_id": order_id},
        )

    refunded_items_ngwee = (
        item_ngwee_override
        if item_ngwee_override is not None
        else _order_item_total_ngwee(service_client, order_id)
    )

    def _amounts() -> tuple[
        CouponRefundShare, int, Lane1RefundAmount | None, Lane2RefundBreakdown | None
    ]:
        # ``ignore_coupon_share``: refunding a late collection returns the cash that
        # actually arrived, which never included a coupon share.
        share = (
            CouponRefundShare()
            if ignore_coupon_share
            else _coupon_share(
                service_client,
                order=order,
                order_id=order_id,
                refunded_items_ngwee=refunded_items_ngwee,
            )
        )
        amount, l1, l2 = _compute_lane_amounts(
            service_client=service_client,
            order=order,
            order_id=order_id,
            lane=lane,
            return_transport_ngwee=return_transport_ngwee,
            item_ngwee_override=item_ngwee_override,
            delivery_fee_ngwee_override=delivery_fee_ngwee_override,
            coupon_share=share,
            full_item_refund=full_item_refund,
        )
        if amount <= 0:
            raise AppError(
                "refund_amount_zero",
                "Computed refund amount is zero",
                422,
                {"order_id": order_id, "lane": lane},
            )
        return share, amount, l1, l2

    # Fail fast before claiming the gate (a zero refund must never claim it).
    coupon_share, refund_amount, lane1, lane2 = _amounts()

    if from_suspense:
        # Late collection parked in door_payment_suspense: it is not in this order's
        # escrow, so the escrow gate (which would also block a live order's release),
        # the escrow cap and the per-order paid cap do not apply. The refund is
        # bounded by its own source key (one per payment) and fixed amount.
        assert lane1 is not None
        suspense_breakdown = _lane1_breakdown(lane1, RefundPhase.PRE_RELEASE)
        suspense_breakdown["idempotency_key"] = source_key
        suspense_breakdown["funds_source"] = "suspense"
        if item_ngwee_override is not None:
            suspense_breakdown["item_ngwee_override"] = item_ngwee_override
        if delivery_fee_ngwee_override is not None:
            suspense_breakdown["delivery_fee_ngwee_override"] = delivery_fee_ngwee_override
        return _insert_and_complete_suspense_refund(
            service_client=service_client,
            order_id=order_id,
            vendor_id=vendor_id,
            source_key=source_key,
            refund_amount=refund_amount,
            lane1=lane1,
            breakdown=suspense_breakdown,
            return_transport_ngwee=return_transport_ngwee,
            customer_rail=customer_rail,
            customer_momo=customer_momo,
        )

    # D17 single-drain: decide phase under the shared order escrow gate so a
    # concurrent release cannot also drain escrow after we chose PRE_RELEASE.
    try:
        gate_decision = decide_refund_phase_under_gate(order_id)
    except OrderMoneyGateError as exc:
        if exc.code == "release_in_progress":
            raise AppError(
                "release_in_progress",
                "Vendor release is in progress; retry refund shortly",
                409,
                {"order_id": order_id},
            ) from exc
        raise AppError(
            "refund_gate_failed",
            "Could not claim escrow for refund",
            503,
            {"order_id": order_id, "reason": exc.code},
        ) from exc
    phase = (
        RefundPhase.POST_RELEASE
        if gate_decision.phase == "post_release"
        else RefundPhase.PRE_RELEASE
    )
    # Cancelled event whose pre-event advance was recovered into escrow
    # (event_advance_recovery): the buyer is refunded from escrow like a pre-release
    # refund; the organiser's share is already an organiser_receivable, so no
    # vendor clawback is posted.
    if phase == RefundPhase.POST_RELEASE and _order_advance_recovered(order_id):
        phase = RefundPhase.PRE_RELEASE
    # Admin-driven refunds (admin /refunds/execute, dispute resolution) must never pay
    # the customer once escrow already went to the vendor: the vendor was paid, so the
    # order would be paid twice. Customer/vendor return lanes keep their clawback path.
    # Re-drives of an existing refund row returned earlier and never reach this line.
    if phase == RefundPhase.POST_RELEASE and override_actor is not None:
        raise AppError(
            "refund_after_release_blocked",
            "Escrow was already released to the vendor; an admin refund would pay the order twice",
            409,
            {"order_id": order_id},
        )
    if coupon_share.discount_ngwee > 0:
        # The coupon share already returned by earlier refunds on this order is
        # re-read now that the order money gate is decided, so a refund that
        # committed while we waited on the gate is counted (no double return).
        coupon_share, refund_amount, lane1, lane2 = _amounts()

    # Event phased releases post release_to_vendor for ~50% net while the rest
    # remains in escrow. The gate treats ANY release_to_vendor as post_release,
    # so a naive full clawback would MoMo-refund the customer from platform cash
    # while stranding phase-2 escrow and over-clawing the vendor. Fail closed
    # until a hybrid drain (escrow remainder + clawback released) ships.
    if phase == RefundPhase.POST_RELEASE:
        summary = summarize_order_release_ledger(order_id)
        remaining_escrow_ngwee = (
            summary.charge_received_ngwee
            - summary.commission_captured_ngwee
            - summary.delivery_fee_captured_ngwee
            - summary.vendor_released_ngwee
            - summary.refund_drained_ngwee
            + summary.advance_recovered_ngwee
        )
        if remaining_escrow_ngwee > 0:
            raise AppError(
                "partial_release_refund_blocked",
                "Refund blocked: order has a partial vendor release with escrow remaining",
                409,
                {
                    "order_id": order_id,
                    "remaining_escrow_ngwee": remaining_escrow_ngwee,
                    "vendor_released_ngwee": summary.vendor_released_ngwee,
                },
            )
    else:
        # Multi-item returns may stack PRE_RELEASE drains. Cap against remaining
        # escrow when charge legs are order-linked (skip when charge is only on
        # checkout_group — remaining would under-read as 0 and false-block).
        summary = summarize_order_release_ledger(order_id)
        if summary.charge_received_ngwee > 0:
            remaining_escrow_ngwee = (
                summary.charge_received_ngwee
                - summary.commission_captured_ngwee
                - summary.delivery_fee_captured_ngwee
                - summary.vendor_released_ngwee
                - summary.refund_drained_ngwee
                + summary.advance_recovered_ngwee
            )
            if refund_amount + coupon_share.promo_return_ngwee > remaining_escrow_ngwee:
                raise AppError(
                    "refund_exceeds_escrow",
                    "Refund amount exceeds remaining escrow for this order",
                    409,
                    {
                        "order_id": order_id,
                        "refund_ngwee": refund_amount,
                        "remaining_escrow_ngwee": remaining_escrow_ngwee,
                    },
                )

    # Cumulative cap, both phases: refunds already committed on this order plus this
    # one must not exceed what the customer paid (double refund on a released order,
    # return + dispute on the same order, ...).
    try:
        _assert_within_paid_cap(
            service_client,
            order=order,
            order_id=order_id,
            new_refund_ngwee=refund_amount,
            new_promo_return_ngwee=coupon_share.promo_return_ngwee,
        )
    except AppError as exc:
        # A concurrent call with the SAME key may have inserted its row between our
        # first lookup and this check; that row then counts against the cap, so it
        # would make us reject our own refund. Return/resume the winner instead.
        # Any other (genuine) overrun, or no same-key row, still fails closed.
        if getattr(exc, "code", None) != "refund_exceeds_paid":
            raise
        winner = _find_existing_refund(service_client, source_key=source_key)
        if winner is None:
            raise
        return _return_or_resume_same_key(
            service_client,
            row=winner,
            return_transport_ngwee=return_transport_ngwee,
            customer_rail=customer_rail,
            customer_momo=customer_momo,
        )

    refund_id = str(uuid.uuid4())
    breakdown: dict[str, Any]
    if lane == 1:
        assert lane1 is not None
        breakdown = _lane1_breakdown(lane1, phase)
    else:
        assert lane2 is not None
        breakdown = _lane2_breakdown(lane2, phase)
    if dispute_id:
        breakdown["dispute_id"] = dispute_id
    breakdown["idempotency_key"] = source_key
    if item_ngwee_override is not None:
        breakdown["item_ngwee_override"] = item_ngwee_override
    if delivery_fee_ngwee_override is not None:
        breakdown["delivery_fee_ngwee_override"] = delivery_fee_ngwee_override
    if full_item_refund:
        breakdown["full_item_refund"] = True
        if phase == RefundPhase.POST_RELEASE and lane == 2 and item_ngwee_override is not None:
            # Pilot change-of-mind after the shop was paid: the shop gives back only the net
            # it received; Convergeo refunds its own commission on the item (decided once
            # here, so a crash-resume posts the same split).
            # The commission was captured on the snapshot line total, which a vendor-funded
            # coupon already reduced; a platform-funded coupon leaves it at full price.
            commission_basis = item_ngwee_override
            if coupon_share.discount_ngwee > 0 and coupon_share.funder != "platform":
                commission_basis = max(0, item_ngwee_override - coupon_share.discount_ngwee)
            commission_back = commission_for_refunded_item(
                order.get("commission_snapshot") or {},
                item_ngwee=commission_basis,
                listing_id=commission_listing_id,
            )
            if coupon_share.promo_return_ngwee > 0:
                # Platform-funded coupon: the split is not bounded against the promo
                # share yet, so keep the old full-net clawback (pilot coupons are
                # vendor-funded only).
                commission_back = 0
            if commission_back > 0:
                # Never return more than the commission actually captured at release
                # (a pre-release partial refund scaled it) less earlier returns.
                commission_back = min(
                    commission_back,
                    _commission_still_returnable(service_client, order_id),
                )
            if commission_back > 0:
                breakdown["commission_return_ngwee"] = commission_back
    if coupon_share.discount_ngwee > 0:
        # What the customer did not pay is never refunded to them: the share
        # stays with the funder (platform share returns to marketing_expense).
        breakdown["coupon_discount_ngwee"] = coupon_share.discount_ngwee
        breakdown["coupon_funder"] = coupon_share.funder
        breakdown["promo_return_ngwee"] = coupon_share.promo_return_ngwee

    ledger_key_base = source_key

    insert_row = {
        "id": refund_id,
        "order_id": order_id,
        "source_key": source_key,
        "lane": lane,
        "breakdown": breakdown,
        "amount_ngwee": refund_amount,
        "status": "processing",
    }
    try:
        insert_response = service_client.client.table("refunds").insert(insert_row).execute()
    except APIError as exc:
        # Source-key unique index rejected a concurrent/retried second insert for
        # this caller. Resume the winner if mid-flight; return completed as-is.
        if getattr(exc, "code", None) != _UNIQUE_VIOLATION:
            raise
        raced = _find_existing_refund(service_client, source_key=source_key)
        if raced is None:
            raise
        return _return_or_resume_same_key(
            service_client,
            row=raced,
            return_transport_ngwee=return_transport_ngwee,
            customer_rail=customer_rail,
            customer_momo=customer_momo,
        )
    inserted = _single_row(insert_response)
    if inserted is not None:
        refund_id = str(inserted.get("id", refund_id))

    # Re-verify the cap now that our row is visible. The phase gate's advisory lock
    # is released when it commits, so two concurrent refunds with different source
    # keys can both pass the pre-check; each now sees the other and the loser fails
    # closed BEFORE any ledger leg or payout is written.
    try:
        if _order_is_cod(order):
            _wait_for_order_money_lock(order_id)
        _assert_within_paid_cap(
            service_client,
            order=order,
            order_id=order_id,
            new_refund_ngwee=0,
            new_promo_return_ngwee=0,
        )
    except AppError:
        _mark_refund_failed_for_cap(service_client, refund_id=refund_id, breakdown=breakdown)
        raise

    return _complete_refund_money_path(
        service_client=service_client,
        refund_id=refund_id,
        order_id=order_id,
        vendor_id=vendor_id,
        lane=lane,
        phase=phase,
        refund_amount=refund_amount,
        breakdown=breakdown,
        ledger_key_base=ledger_key_base,
        lane1=lane1,
        lane2=lane2,
        customer_rail=customer_rail,
        customer_momo=customer_momo,
        created=True,
    )


def vendor_payable_clawback_outstanding(vendor_payable_balance_ngwee: int) -> int:
    """Expose clawback balance helper for payout netting (M08-P09)."""
    return clawback_outstanding_from_payable_balance(vendor_payable_balance_ngwee)
