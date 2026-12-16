"""Hand refunds for returns on cash (pay at the door) orders.

The vendor's accept parks the return in ``awaiting_hand_refund`` (see
``lane1._accept_cod_return_for_hand_refund``). The business then refunds the buyer by
Mobile Money by hand, and an admin records it here: amount, reference, who, when.
Nothing in this module moves money, posts a ledger leg or calls Lenco.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from typing import Any

from app.errors import AppError
from app.services.escrow.release_accounting import delivery_funding_idempotency_key
from app.services.ledger.engine import (
    LedgerError,
    _fetch_transaction_by_idempotency_key,
    ensure_vendor_ledger_accounts,
    post_transaction,
)
from app.services.ledger.templates import LedgerTemplate
from app.services.refunds.execute import _cod_cash_collected
from app.services.returns import hand_refund_policy as policy
from app.services.returns.lane1 import (
    HAND_REFUND_PENDING_STATUS,
    ServiceRoleClient,
    _item_ngwee,
    _load_order_row,
    _load_return_row,
    _rows,
    _single_row,
    shop_funded_delivery_ngwee,
)

MAX_REFERENCE_LEN = 120
_MSISDN_RE = re.compile(r"^\+260[0-9]{9}$")


def _refund_cap_ngwee(return_row: dict[str, Any]) -> int:
    breakdown = return_row.get("fee_breakdown")
    total = breakdown.get("total_ngwee") if isinstance(breakdown, dict) else None
    return total if isinstance(total, int) and not isinstance(total, bool) else 0


def list_awaiting_hand_refunds(service_client: ServiceRoleClient) -> list[dict[str, Any]]:
    """Returns the vendor accepted on cash orders that still need a hand refund."""
    response = (
        service_client.client.table("returns")
        .select("*")
        .eq("status", HAND_REFUND_PENDING_STATUS)
        .execute()
    )
    out: list[dict[str, Any]] = []
    for ret in _rows(response):
        item_rows = _rows(
            service_client.client.table("order_items")
            .select("id, order_id, qty, title_snapshot")
            .eq("id", str(ret["order_item_id"]))
            .execute()
        )
        if not item_rows:
            continue
        item = item_rows[0]
        order = _load_order_row(service_client, str(item["order_id"]))
        out.append(
            {
                "id": str(ret["id"]),
                "order_id": str(item["order_id"]),
                "customer_id": str(order.get("customer_id") or ""),
                "item_title": item.get("title_snapshot") or "Item",
                "item_qty": item.get("qty", 1),
                "refund_ngwee": _refund_cap_ngwee(ret),
                "created_at": ret.get("created_at"),
                "updated_at": ret.get("updated_at"),
            }
        )
    out.sort(key=lambda row: str(row.get("updated_at") or ""))
    return out


def _split_refund(
    service_client: ServiceRoleClient, *, return_row: dict[str, Any]
) -> tuple[str, str, int, int, int]:
    """(order_id, vendor_id, vendor_net, commission, delivery) for the returned item.

    Commission comes from the order's purchase-time snapshot (same source as the
    release). A one-item order uses the order's exact commission; otherwise the item's
    share, rounded down (Convergeo absorbs any rounding).
    """
    from app.services.escrow.release_accounting import compute_release_amounts
    from app.services.payments.cod import _load_cod_order

    items = _rows(
        service_client.client.table("order_items")
        .select("*")
        .eq("id", str(return_row["order_item_id"]))
        .execute()
    )
    if not items:
        raise AppError(code="not_found", message="Order item not found", http_status=404)
    item_ngwee = _item_ngwee(items[0])
    order_id = str(items[0]["order_id"])
    ctx = _load_cod_order(order_id)
    amounts = compute_release_amounts(
        order_id=order_id, gross_ngwee=ctx.items_ngwee, commission_snapshot=ctx.commission_snapshot
    )
    if ctx.items_ngwee <= 0 or item_ngwee <= 0 or item_ngwee > ctx.items_ngwee:
        raise AppError(
            code="hand_refund_breakdown_mismatch",
            message="The returned item does not fit the order total",
            http_status=409,
        )
    commission = (
        amounts.commission_ngwee
        if item_ngwee == ctx.items_ngwee
        else amounts.commission_ngwee * item_ngwee // ctx.items_ngwee
    )
    breakdown = return_row.get("fee_breakdown")
    delivery = breakdown.get("delivery_ngwee") if isinstance(breakdown, dict) else 0
    delivery = delivery if isinstance(delivery, int) and delivery > 0 else 0
    return order_id, ctx.vendor_id, item_ngwee - commission, commission, delivery


def record_hand_refund(
    service_client: ServiceRoleClient,
    *,
    return_id: str,
    amount_ngwee: int,
    reference: str,
    refunded_on: date,
    momo_number: str,
    admin_user_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Mark a return refunded by hand. Returns ``(before, updated_row)`` for the audit log."""
    ref = reference.strip()
    if not ref or len(ref) > MAX_REFERENCE_LEN:
        raise AppError(
            code="validation_error",
            message="A refund reference (1 to 120 characters) is required",
            http_status=422,
        )
    if not _MSISDN_RE.match(momo_number):
        raise AppError(
            code="validation_error",
            message="The Mobile Money number must look like +260971234567",
            http_status=422,
        )
    if refunded_on > datetime.now(UTC).date():
        raise AppError(
            code="validation_error",
            message="The refund date cannot be in the future",
            http_status=422,
        )
    return_row = _load_return_row(service_client, return_id)
    if str(return_row.get("status")) != HAND_REFUND_PENDING_STATUS:
        raise AppError(
            code="return_not_awaiting_hand_refund",
            message="This return is not waiting for a hand refund",
            http_status=409,
            details={"status": return_row.get("status")},
        )
    cap = _refund_cap_ngwee(return_row)
    if amount_ngwee <= 0 or amount_ngwee > cap:
        raise AppError(
            code="hand_refund_amount_invalid",
            message="The refund amount must be above zero and not more than the return allows",
            http_status=422,
            details={"max_ngwee": cap},
        )
    if amount_ngwee != cap:
        # The ledger entry follows what the return entitles; a part refund would need a
        # different split, so it is refused rather than guessed.
        raise AppError(
            code="hand_refund_amount_mismatch",
            message="Record the full refund amount shown for this return",
            http_status=422,
            details={"expected_ngwee": cap},
        )
    order_id, vendor_id, vendor_net, commission, delivery = _split_refund(
        service_client, return_row=return_row
    )
    shop_credit = _shop_delivery_credit(service_client, return_row=return_row, order_id=order_id)
    if vendor_net + commission + delivery != cap:
        raise AppError(
            code="hand_refund_breakdown_mismatch",
            message="The refund does not match the item and delivery amounts",
            http_status=409,
            details={"expected_ngwee": cap},
        )
    if not _cod_cash_collected(order_id):
        raise AppError(
            code="cod_not_collected",
            message="The cash for this order has not been confirmed as collected yet",
            http_status=409,
            details={"order_id": order_id},
        )
    before = {
        "id": str(return_row["id"]),
        "status": str(return_row.get("status")),
        "max_ngwee": cap,
    }
    # Claim the return first (status stays awaiting, the record fields are stamped). A
    # cancel only wins while the claim is empty, so a cancel can never land between the
    # ledger posting and the status change, and two admins cannot both post.
    recorded_at = datetime.now(UTC).isoformat()
    claim_fields: dict[str, Any] = {
        "hand_refund_ngwee": amount_ngwee,
        "hand_refund_reference": ref,
        "hand_refund_recorded_by": admin_user_id,
        "hand_refund_date": refunded_on.isoformat(),
        "hand_refund_msisdn": momo_number,
        "hand_refund_recorded_at": recorded_at,
    }
    claimed = _rows(
        service_client.client.table("returns")
        .update(claim_fields)
        .eq("id", return_id)
        .eq("status", HAND_REFUND_PENDING_STATUS)
        .is_("hand_refund_recorded_at", "null")
        .execute()
    )
    if not claimed:
        raise AppError(
            code="return_transition_conflict",
            message="Concurrent transition changed return state",
            http_status=409,
        )
    # One ledger entry per return: the idempotency key makes a retry or a second admin
    # resolve to the same posting. Escrow is never touched (see hand_refund template).
    try:
        ensure_vendor_ledger_accounts(vendor_id)
        posted = post_transaction(
            idempotency_key=f"return-{return_id}-hand-refund",
            template=LedgerTemplate.HAND_REFUND,
            order_id=order_id,
            vendor_id=vendor_id,
            vendor_net_ngwee=vendor_net,
            commission_ngwee=commission,
            delivery_ngwee=delivery,
            shop_delivery_credit_ngwee=shop_credit,
        )
    except LedgerError as exc:
        _release_claim(service_client, return_id)
        raise AppError(
            code="ledger_account_unavailable",
            message="Could not post the refund to the ledger; nothing was recorded",
            http_status=503,
        ) from exc
    # Compare-and-set on the status: two admins recording at once cannot both win.
    response = (
        service_client.client.table("returns")
        .update({"status": "completed"})
        .eq("id", return_id)
        .eq("status", HAND_REFUND_PENDING_STATUS)
        .execute()
    )
    row = _single_row(response)
    if row is None:
        rows = _rows(response)
        if not rows:
            raise AppError(
                code="return_transition_conflict",
                message="Concurrent transition changed return state",
                http_status=409,
            )
        row = rows[0]
    row = {**row, "_ledger_transaction_id": posted.id}
    return before, row


def _shop_delivery_credit(
    service_client: ServiceRoleClient, *, return_row: dict[str, Any], order_id: str
) -> int:
    """Delivery charge given back to the shop on a shop-fault return (pilot rule).

    Only a shop-fault (lane 1) return that holds the order's delivery claim gets it, so it
    happens once per order; change of mind never does. The rule lives in
    ``hand_refund_policy``.
    """
    if not policy.SHOP_FAULT_REVERSES_SHOP_FUNDED_DELIVERY:
        return 0
    if int(return_row.get("lane") or 0) != 1:
        return 0
    if str(return_row.get("delivery_refund_order_id") or "") != order_id:
        return 0
    funded = shop_funded_delivery_ngwee(_load_order_row(service_client, order_id))
    if funded <= 0:
        return 0
    # Give back only a charge that was really booked: collection and the shop's delivery
    # charge post in separate steps, so a crash between them must not create a credit.
    try:
        charged = _fetch_transaction_by_idempotency_key(delivery_funding_idempotency_key(order_id))
    except Exception as exc:  # noqa: BLE001 - lookup failure must fail closed
        raise AppError(
            code="ledger_account_unavailable",
            message="Could not check the shop's delivery charge; nothing was recorded",
            http_status=503,
        ) from exc
    return funded if charged else 0


def _release_claim(service_client: ServiceRoleClient, return_id: str) -> None:
    """Undo the claim when the ledger posting failed, so the admin can try again."""
    service_client.client.table("returns").update(
        {
            "hand_refund_ngwee": None,
            "hand_refund_reference": None,
            "hand_refund_recorded_by": None,
            "hand_refund_date": None,
            "hand_refund_msisdn": None,
            "hand_refund_recorded_at": None,
        }
    ).eq("id", return_id).eq("status", HAND_REFUND_PENDING_STATUS).execute()


def cancel_hand_refund(
    service_client: ServiceRoleClient, *, return_id: str, reason: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Admin cancels a return waiting for a hand refund (e.g. the item never came back).

    ``awaiting_hand_refund`` -> ``rejected``, compare-and-set. No money moved before this
    point, so nothing is reversed; the order's earnings are no longer frozen by this
    return and the buyer may ask again. Returns ``(before, updated_row)`` for the audit.
    """
    text = reason.strip()
    if not text or len(text) > 500:
        raise AppError(
            code="validation_error",
            message="A reason (1 to 500 characters) is required",
            http_status=422,
        )
    return_row = _load_return_row(service_client, return_id)
    if str(return_row.get("status")) != HAND_REFUND_PENDING_STATUS:
        raise AppError(
            code="return_not_awaiting_hand_refund",
            message="This return is not waiting for a hand refund",
            http_status=409,
            details={"status": return_row.get("status")},
        )
    before = {"id": str(return_row["id"]), "status": str(return_row.get("status"))}
    response = (
        service_client.client.table("returns")
        .update({"status": "rejected", "delivery_refund_order_id": None})
        .eq("id", return_id)
        .eq("status", HAND_REFUND_PENDING_STATUS)
        .is_("hand_refund_recorded_at", "null")
        .execute()
    )
    rows = _rows(response)
    if not rows:
        raise AppError(
            code="return_transition_conflict",
            message="This refund is being recorded or was changed; it cannot be cancelled now",
            http_status=409,
        )
    return before, rows[0]
