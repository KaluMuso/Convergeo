"""Where an operator-initiated refund may be sent (qa-1 #1194).

Founder rule (pilot): a refund goes only to the Mobile Money number that paid,
else a phone the customer proved by SMS code; card-only orders park for support.
Lane-1 returns and event refund jobs already use
``load_customer_refund_destination``; this applies the same rule to the operator
paths (admin refund execute, admin dispute decide, dispute resolve), which used to
send money to whatever ``customer_momo`` the request carried.

The request may still carry a number as a confirmation; when it does, it must be
the same number (normalised MSISDN). It can never redirect the money.
"""

from __future__ import annotations

from typing import Any, cast

from app.errors import AppError
from app.services.identity import AuthLookupError
from app.services.refunds.payout_port import CustomerRail


def _digits(value: str) -> str:
    digits = "".join(ch for ch in value if ch.isdigit())
    if len(digits) == 10 and digits.startswith("0"):
        return "260" + digits[1:]
    if len(digits) == 9:
        return "260" + digits
    return digits


def _mask(number: str) -> str:
    digits = _digits(number)
    return f"…{digits[-3:]}" if len(digits) >= 3 else "…"


def _order_customer_id(service_client: Any, order_id: str) -> str:
    response = (
        service_client.client.table("orders")
        .select("customer_id")
        .eq("id", order_id)
        .maybe_single()
        .execute()
    )
    row = getattr(response, "data", None)
    customer_id = row.get("customer_id") if isinstance(row, dict) else None
    if not isinstance(customer_id, str) or not customer_id:
        raise AppError(code="not_found", message="Order not found", http_status=404)
    return customer_id


def resolve_operator_refund_destination(
    service_client: Any,
    *,
    order_id: str,
    requested_momo: str | None,
) -> tuple[str, CustomerRail]:
    """Return the verified ``(number, rail)`` for this order's refund, or refuse.

    - 503 ``refund.destination_check_unavailable`` when Supabase Auth is down.
    - 422 ``refund.destination_unverified`` when no proven number exists (card-only
      order with no SMS-confirmed phone): support confirms one, nothing is sent.
    - 422 ``refund.destination_mismatch`` when the request names a different number.
    """
    from app.services.events.refund_jobs import load_customer_refund_destination

    customer_id = _order_customer_id(service_client, order_id)
    try:
        destination = load_customer_refund_destination(
            cast(Any, service_client), order_id=order_id, customer_id=customer_id
        )
    except AuthLookupError as exc:
        raise AppError(
            code="refund.destination_check_unavailable",
            message="Could not check the customer's refund number right now. Try again shortly.",
            http_status=503,
        ) from exc
    if destination is None:
        raise AppError(
            code="refund.destination_unverified",
            message=(
                "No verified Mobile Money number for this customer. "
                "Support must confirm one before the refund can be sent."
            ),
            http_status=422,
        )
    number, rail = destination
    if requested_momo is not None and requested_momo.strip():
        if _digits(requested_momo) != _digits(number):
            raise AppError(
                code="refund.destination_mismatch",
                message=(
                    "Refunds go only to the number that paid (or the customer's "
                    "verified phone). The number entered is different."
                ),
                http_status=422,
                details={"expected_number_ending": _mask(number)},
            )
    return number, rail
