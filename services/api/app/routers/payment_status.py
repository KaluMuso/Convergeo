"""Customer-scoped payment status polling and retry for checkout pending UX."""

from __future__ import annotations

import logging
from typing import Annotated, Any, Literal, Protocol

from app.core.auth import CurrentUser, get_current_user
from app.core.ratelimit import bump_rate_counter, get_client_ip, raise_rate_limited
from app.core.ratelimit_policies import PAYMENT_WRITE
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.checkout_payment import (
    MomoRail,
    _is_valid_payer_number,
    _normalize_payer_number,
    derive_momo_rail_from_number,
)
from app.schemas.base import NgweeInt, StrictModel
from app.services.orders.state import ActorRole
from app.services.orders.unpaid_window import pay_later_for_checkout
from app.services.payments.base import (
    PaymentStrategy,
)
from app.services.payments.initiate import InitiatePaymentRequest, initiate_checkout_payment
from app.services.payments.network import network_for_msisdn, rail_matches_number
from app.services.payments.registry import get
from app.services.payments.state import PaymentStatus
from app.services.payments.unanswered import (
    BUYER_MIN_AGE_SECONDS,
    UnansweredOutcome,
    cancel_unanswered_attempt,
)
from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/payments", tags=["payments"])

WAITING_STATUSES = frozenset(
    {
        PaymentStatus.INITIATED.value,
        PaymentStatus.USSD_PUSHED.value,
        PaymentStatus.PAY_OFFLINE.value,
    }
)
RETRYABLE_STATUSES = frozenset(
    {
        PaymentStatus.FAILED.value,
        PaymentStatus.EXPIRED.value,
        PaymentStatus.CANCELLED.value,
    }
)
PaymentStatusLiteral = Literal[
    "initiated",
    "ussd_pushed",
    "pay_offline",
    "success",
    "failed",
    "expired",
    "cancelled",
    "cod",
]


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


class PaymentStatusResponse(StrictModel):
    checkout_group_id: str
    payment_id: str | None
    status: PaymentStatusLiteral
    amount_ngwee: NgweeInt
    rail: str | None = None
    cod: bool
    order_id: str
    payer_phone: str | None = None
    #: This attempt is over or cannot be opened, but the order still waits for payment
    #: (pay-later only). Set for a cancelled attempt and for an unpaid card attempt.
    order_kept: bool = False


class PaymentRetryRequest(StrictModel):
    checkout_group_id: str
    payer_number: str | None = Field(default=None, max_length=20)
    # Preferred MoMo rail for first initiate when no prior payment row exists.
    rail: Literal["mtn", "airtel"] | None = None


class PaymentCancelRequest(StrictModel):
    checkout_group_id: str


class PaymentCancelResponse(StrictModel):
    checkout_group_id: str
    result: Literal["cancelled"]
    #: True while the order still waits for payment (pay-later): pay this one, not a new one.
    order_kept: bool = False


class PaymentRetryResponse(StrictModel):
    checkout_group_id: str
    payment_id: str
    status: PaymentStatusLiteral
    order_count: int


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)]


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return None


def _load_checkout_group(
    service: ServiceRoleClient,
    checkout_group_id: str,
) -> dict[str, Any] | None:
    response = (
        service.client.table("checkout_groups")
        .select("id, customer_id, total_ngwee, status")
        .eq("id", checkout_group_id)
        .maybe_single()
        .execute()
    )
    return _single_row(response)


def _assert_group_owner(group: dict[str, Any] | None, customer_id: str) -> dict[str, Any]:
    if group is None:
        raise AppError(
            code="not_found",
            message="Checkout group not found",
            http_status=404,
            details={"checkout_group_id": "unknown"},
        )
    if str(group.get("customer_id")) != customer_id:
        raise AppError(
            code="forbidden",
            message="You do not have access to this checkout group",
            http_status=403,
        )
    return group


def _load_orders_for_group(
    service: ServiceRoleClient,
    checkout_group_id: str,
) -> list[dict[str, Any]]:
    response = (
        service.client.table("orders")
        .select("id, cod, customer_id, status")
        .eq("checkout_group_id", checkout_group_id)
        .order("created_at", desc=False)
        .execute()
    )
    rows = _rows(response)
    if rows:
        return rows
    obligation = _single_row(
        service.client.table("service_payment_obligations")
        .select("order_id")
        .eq("checkout_group_id", checkout_group_id)
        .maybe_single()
        .execute()
    )
    if obligation:
        return _rows(
            service.client.table("orders")
            .select("id, cod, customer_id, status")
            .eq("id", obligation["order_id"])
            .execute()
        )
    return []


def _load_latest_payment(
    service: ServiceRoleClient,
    checkout_group_id: str,
) -> dict[str, Any] | None:
    response = (
        service.client.table("payments")
        .select("id, checkout_group_id, status, amount_ngwee, rail, raw, created_at, updated_at")
        .eq("checkout_group_id", checkout_group_id)
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    rows = _rows(response)
    return rows[0] if rows else None


def _load_payment_by_id(
    service: ServiceRoleClient,
    payment_id: str,
) -> dict[str, Any] | None:
    response = (
        service.client.table("payments")
        .select("id, checkout_group_id, status, amount_ngwee, rail, raw, created_at, updated_at")
        .eq("id", payment_id)
        .maybe_single()
        .execute()
    )
    return _single_row(response)


def _extract_payer_phone(payment: dict[str, Any] | None) -> str | None:
    if payment is None:
        return None
    raw = payment.get("raw")
    if not isinstance(raw, dict):
        return None
    for key in ("payer_phone", "phone", "payer_number"):
        value = raw.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    collection = raw.get("collection")
    if isinstance(collection, dict):
        phone = collection.get("phone")
        if isinstance(phone, str) and phone.strip():
            return phone.strip()
    return None


def _build_status_response(
    *,
    group: dict[str, Any],
    orders: list[dict[str, Any]],
    payment: dict[str, Any] | None,
) -> PaymentStatusResponse:
    checkout_group_id = str(group["id"])
    if not orders:
        raise AppError(
            code="orders.not_found",
            message="No orders found for this checkout group",
            http_status=404,
            details={"checkout_group_id": checkout_group_id},
        )

    cod = any(bool(order.get("cod")) for order in orders)
    order_id = str(orders[0]["id"])
    total_raw = group.get("total_ngwee", 0)
    amount_ngwee = int(total_raw) if isinstance(total_raw, int) else 0

    if cod:
        return PaymentStatusResponse(
            checkout_group_id=checkout_group_id,
            payment_id=None,
            status="cod",
            amount_ngwee=amount_ngwee,
            rail=None,
            cod=True,
            order_id=order_id,
            payer_phone=None,
        )

    if payment is None:
        raise AppError(
            code="payment.not_found",
            message="No payment found for this checkout group",
            http_status=404,
            details={"checkout_group_id": checkout_group_id},
        )

    payment_amount = payment.get("amount_ngwee")
    if isinstance(payment_amount, int) and payment_amount > 0:
        amount_ngwee = payment_amount

    status_raw = payment.get("status")
    status = str(status_raw) if isinstance(status_raw, str) else PaymentStatus.INITIATED.value

    return PaymentStatusResponse(
        checkout_group_id=checkout_group_id,
        payment_id=str(payment["id"]),
        status=status,  # type: ignore[arg-type]
        amount_ngwee=amount_ngwee,
        rail=str(payment["rail"]) if payment.get("rail") is not None else None,
        cod=False,
        order_id=order_id,
        payer_phone=_extract_payer_phone(payment),
    )


async def _create_retry_payment_attempt(
    service: ServiceRoleClient,
    *,
    request: InitiatePaymentRequest,
    actor_id: str,
    strategy: PaymentStrategy | None = None,
) -> tuple[str, PaymentStatus]:
    result = await initiate_checkout_payment(service, request, actor_id=actor_id, strategy=strategy)
    return result.payment_id, result.status


@router.get("/status", response_model=PaymentStatusResponse)
async def get_payment_status(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    group: str | None = Query(default=None, min_length=1),
    payment: str | None = Query(default=None, min_length=1),
) -> PaymentStatusResponse:
    if not group and not payment:
        raise AppError(
            code="validation_error",
            message="Provide group or payment query parameter",
            http_status=422,
            details={"fields": ["group", "payment"]},
        )

    checkout_group_id: str
    latest_payment: dict[str, Any] | None

    if payment:
        payment_row = _load_payment_by_id(service, payment)
        if payment_row is None:
            raise AppError(
                code="not_found",
                message="Payment not found",
                http_status=404,
                details={"payment_id": payment},
            )
        checkout_group_id = str(payment_row["checkout_group_id"])
        group_row = _assert_group_owner(
            _load_checkout_group(service, checkout_group_id),
            current_user.id,
        )
        latest_payment = payment_row
    else:
        assert group is not None
        checkout_group_id = group
        group_row = _assert_group_owner(
            _load_checkout_group(service, checkout_group_id),
            current_user.id,
        )
        latest_payment = _load_latest_payment(service, checkout_group_id)

    orders = _load_orders_for_group(service, checkout_group_id)
    for order in orders:
        if str(order.get("customer_id")) != current_user.id:
            raise AppError(
                code="forbidden",
                message="You do not have access to this checkout group",
                http_status=403,
            )

    status = _build_status_response(group=group_row, orders=orders, payment=latest_payment)
    # The card page asks when it cannot open; the phone page only after a cancelled attempt.
    if status.status == PaymentStatus.CANCELLED.value or (
        status.rail == "card" and status.status != PaymentStatus.SUCCESS.value
    ):
        status.order_kept = pay_later_for_checkout(service.client, checkout_group_id)
    return status


@router.post("/retry", response_model=PaymentRetryResponse)
async def retry_payment(
    request: Request,
    body: PaymentRetryRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> PaymentRetryResponse:
    ip_key = get_client_ip(request) or "unknown"
    # Fail open on limiter/DB errors (consistent with the rest of the limiter):
    # an outage must never block a customer from completing payment.
    try:
        allowed_ip, retry_ip = bump_rate_counter(
            scope=PAYMENT_WRITE.scope,
            key=f"ip:{ip_key}",
            window=PAYMENT_WRITE.window,
            limit=PAYMENT_WRITE.limit,
        )
        allowed_user, retry_user = bump_rate_counter(
            scope=PAYMENT_WRITE.scope,
            key=f"user:{current_user.id}",
            window=PAYMENT_WRITE.window,
            limit=PAYMENT_WRITE.limit,
        )
    except Exception:
        logger.warning("payments/retry rate limiter unavailable; failing open", exc_info=True)
        allowed_ip, retry_ip, allowed_user, retry_user = True, 0, True, 0
    if not allowed_ip or not allowed_user:
        raise_rate_limited(
            retry_after=max(retry_ip, retry_user),
            message_key="auth.errors.rate_limited",
        )

    group = _assert_group_owner(
        _load_checkout_group(service, body.checkout_group_id),
        current_user.id,
    )
    orders = _load_orders_for_group(service, body.checkout_group_id)
    if not orders:
        raise AppError(
            code="orders.not_found",
            message="No orders found for this checkout group",
            http_status=404,
        )
    if any(bool(order.get("cod")) for order in orders):
        raise AppError(
            code="payment.cod_no_retry",
            message="Cash on delivery orders do not require payment retry",
            http_status=409,
        )

    order_count = len(orders)
    latest = _load_latest_payment(service, body.checkout_group_id)
    if latest is not None:
        status = str(latest.get("status") or "")
        if status in WAITING_STATUSES:
            raise AppError(
                code="payment.in_progress",
                message="A payment attempt is already in progress",
                http_status=409,
                details={"payment_id": str(latest["id"]), "status": status},
            )
        if status not in RETRYABLE_STATUSES and status != PaymentStatus.SUCCESS.value:
            raise AppError(
                code="payment.not_retryable",
                message="Payment cannot be retried in its current state",
                http_status=409,
                details={"status": status},
            )
        if status == PaymentStatus.SUCCESS.value:
            raise AppError(
                code="payment.already_successful",
                message="Payment already succeeded",
                http_status=409,
            )

    raw_payer = body.payer_number or _extract_payer_phone(latest)
    if not raw_payer:
        raise AppError(
            code="checkout.payer_number_required",
            message="Payer mobile number is required to retry payment",
            http_status=422,
            details={"field": "payer_number"},
        )
    payer_phone = _normalize_payer_number(raw_payer)
    if not _is_valid_payer_number(payer_phone):
        raise AppError(
            code="checkout.invalid_payer_number",
            message="Enter a valid Zambian mobile number (MTN 096/076 or Airtel 097/077)",
            http_status=422,
            details={"field": "payer_number"},
        )

    if body.rail in {"mtn", "airtel"} and not rail_matches_number(payer_phone, body.rail):
        raise AppError(
            code="checkout.rail_number_mismatch",
            message="This number belongs to a different mobile money network",
            http_status=422,
            details={
                "field": "rail",
                "rail": body.rail,
                "detected_rail": network_for_msisdn(payer_phone),
            },
        )

    rail: MomoRail
    if body.rail in {"mtn", "airtel"}:
        rail = body.rail
    elif latest and latest.get("rail") in {"mtn", "airtel"}:
        rail = "mtn" if str(latest["rail"]) == "mtn" else "airtel"
    else:
        rail = derive_momo_rail_from_number(payer_phone)
    total_raw = group.get("total_ngwee", 0)
    amount_ngwee = int(total_raw) if isinstance(total_raw, int) else 0
    first_order_id = str(orders[0]["id"])

    payment_id, new_status = await _create_retry_payment_attempt(
        service,
        request=InitiatePaymentRequest(
            checkout_group_id=body.checkout_group_id,
            amount_ngwee=amount_ngwee,
            rail=rail,
            phone=payer_phone,
            order_id=first_order_id,
        ),
        actor_id=current_user.id,
    )

    orders_after = _load_orders_for_group(service, body.checkout_group_id)
    if len(orders_after) != order_count:
        raise AppError(
            code="orders.duplicate_detected",
            message="Retry must not create duplicate orders",
            http_status=500,
            details={"before": order_count, "after": len(orders_after)},
        )

    return PaymentRetryResponse(
        checkout_group_id=body.checkout_group_id,
        payment_id=payment_id,
        status=new_status.value,
        order_count=order_count,
    )


@router.post("/cancel-attempt", response_model=PaymentCancelResponse)
async def cancel_unanswered_payment(
    request: Request,
    body: PaymentCancelRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> PaymentCancelResponse:
    """Buyer's "Cancel and try again" for a Mobile Money prompt that never came.

    Only after ~60s, only for the caller's own unpaid prepaid order, and only once
    Lenco confirms nothing was collected. Cancels the attempt and the placed order
    (stock and coupon are released); the buyer then checks out again.
    """
    ip_key = get_client_ip(request) or "unknown"
    try:
        allowed_ip, retry_ip = bump_rate_counter(
            scope=PAYMENT_WRITE.scope,
            key=f"ip:{ip_key}",
            window=PAYMENT_WRITE.window,
            limit=PAYMENT_WRITE.limit,
        )
        allowed_user, retry_user = bump_rate_counter(
            scope=PAYMENT_WRITE.scope,
            key=f"user:{current_user.id}",
            window=PAYMENT_WRITE.window,
            limit=PAYMENT_WRITE.limit,
        )
    except Exception:
        logger.warning("payments/cancel-attempt limiter unavailable; failing open", exc_info=True)
        allowed_ip, retry_ip, allowed_user, retry_user = True, 0, True, 0
    if not allowed_ip or not allowed_user:
        raise_rate_limited(
            retry_after=max(retry_ip, retry_user),
            message_key="auth.errors.rate_limited",
        )

    _assert_group_owner(_load_checkout_group(service, body.checkout_group_id), current_user.id)
    orders = _load_orders_for_group(service, body.checkout_group_id)
    for order in orders:
        if str(order.get("customer_id")) != current_user.id:
            raise AppError(
                code="forbidden",
                message="You do not have access to this checkout group",
                http_status=403,
            )
    if any(bool(order.get("cod")) for order in orders):
        raise AppError(
            code="payment.cod_no_retry",
            message="Cash on delivery orders have no payment to cancel",
            http_status=409,
        )

    outcome = await cancel_unanswered_attempt(
        service,
        checkout_group_id=body.checkout_group_id,
        actor_role=ActorRole.CUSTOMER,
        actor_id=current_user.id,
        min_age_seconds=BUYER_MIN_AGE_SECONDS,
        query_status=get("lenco").query_status,
    )
    if outcome == UnansweredOutcome.CANCELLED:
        return PaymentCancelResponse(
            checkout_group_id=body.checkout_group_id,
            result="cancelled",
            order_kept=pay_later_for_checkout(service.client, body.checkout_group_id),
        )
    if outcome == UnansweredOutcome.COLLECTED:
        raise AppError(
            code="payment.already_collected",
            message="Your payment is being confirmed. Do not pay again.",
            http_status=409,
        )
    if outcome == UnansweredOutcome.UNVERIFIED:
        raise AppError(
            code="payment.cancel_unverified",
            message="We could not check the payment with our provider. Try again shortly.",
            http_status=503,
        )
    raise AppError(
        code="payment.nothing_to_cancel",
        message="There is no unanswered payment to cancel yet",
        http_status=409,
    )
