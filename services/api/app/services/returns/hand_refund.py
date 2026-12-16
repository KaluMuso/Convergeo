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
from app.services.returns.lane1 import (
    HAND_REFUND_PENDING_STATUS,
    ServiceRoleClient,
    _load_order_row,
    _load_return_row,
    _rows,
    _single_row,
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
    before = {
        "id": str(return_row["id"]),
        "status": str(return_row.get("status")),
        "max_ngwee": cap,
    }
    # Compare-and-set on the status: two admins recording at once cannot both win.
    response = (
        service_client.client.table("returns")
        .update(
            {
                "status": "completed",
                "hand_refund_ngwee": amount_ngwee,
                "hand_refund_reference": ref,
                "hand_refund_recorded_by": admin_user_id,
                "hand_refund_date": refunded_on.isoformat(),
                "hand_refund_msisdn": momo_number,
                "hand_refund_recorded_at": datetime.now(UTC).isoformat(),
            }
        )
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
    return before, row
