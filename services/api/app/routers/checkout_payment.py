from __future__ import annotations

import logging
import re
from typing import Annotated, Literal, Protocol

from app.core.auth import CurrentUser, get_current_user
from app.core.ratelimit_policies import enforce_registered_policy
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.checkout import _ensure_session_active, _extract_data, _fetch_checkout_group
from app.services.coupons.store import flag_enabled
from app.services.identity import lookup_confirmed_phone
from app.services.orders.events import emit_payment_start_funnel
from app.services.payments.gate import PaymentsDisabledError, payments_enabled
from app.services.payments.network import network_for_msisdn, rail_matches_number
from app.services.pilot_gate import (
    cash_on_delivery_on,
    require_cash_on_delivery,
    require_events_live_for_group,
)
from app.services.pilot_limits import enforce_one_open_cod_order
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from supabase import Client

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/checkout",
    tags=["checkout"],
    dependencies=[Depends(enforce_registered_policy)],
)

ALLOWED_MOMO_RAILS = frozenset({"mtn", "airtel"})
DEFAULT_COD_CAP_NGEWEE = 50_000
PAYER_NUMBER_PATTERN = re.compile(r"^\+260[79]\d{8}$")
# Pilot-only (King, 11 Dec 2026, decision A): while SMS is off, COD is also offered to a
# signed-in account that typed a contact phone at checkout. Default OFF; turn it OFF again
# when SMS is live and the verified-phone rule (3 Dec) applies on its own.
COD_UNVERIFIED_PHONE_FLAG = "cod_unverified_contact_phone"
# Stores the typed number on the checkout group (see routers/checkout.py).
UNVERIFIED_CONTACT_PHONE_FLAG = "checkout_unverified_contact_phone"

PaymentMethod = Literal["momo", "card", "cod"]
MomoRail = Literal["mtn", "airtel"]


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Client: ...


#: Why cash isn't offered. ``not_for_this_order`` is on purpose vague: it covers every rule
#: the buyer isn't told the details of.
CodUnavailableReason = Literal[
    "switched_off",
    "tickets",
    "not_for_this_order",
    "over_limit",
    "phone_not_confirmed",
    "open_cash_order",
]


class PaymentOptionsResponse(BaseModel):
    session_id: str
    subtotal_ngwee: int
    delivery_fee_ngwee: int
    total_ngwee: int
    cod_cap_ngwee: int
    cod_eligible: bool
    #: Set exactly when ``cod_eligible`` is false.
    cod_unavailable_reason: CodUnavailableReason | None = None
    # COD would be offered but the account has no verified phone (pilot unverified contact).
    cod_requires_verified_phone: bool = False
    #: Coupon discount already taken off ``total_ngwee`` (items only, never delivery).
    discount_ngwee: int = 0
    coupon_code: str | None = None
    # Methods actually offered right now. Prepaid rails (momo/card) appear only
    # when the payment kill switch is enabled; COD appears when COD-eligible.
    available_methods: list[PaymentMethod] = Field(default_factory=list)


def available_payment_methods(*, cod_eligible: bool) -> list[PaymentMethod]:
    """Compute the offered payment methods for the current gate + COD state."""
    methods: list[PaymentMethod] = []
    if payments_enabled():
        methods.append("momo")
        methods.append("card")
    if cod_eligible:
        methods.append("cod")
    return methods


class PaymentMethodRequest(BaseModel):
    session_id: str
    method: PaymentMethod
    rail: str | None = None
    payer_number: str | None = Field(default=None, max_length=20)


class PaymentMethodResponse(BaseModel):
    session_id: str
    method: PaymentMethod
    rail: MomoRail | None = None
    payer_number: str | None = None
    subtotal_ngwee: int
    delivery_fee_ngwee: int
    total_ngwee: int
    cod_cap_ngwee: int
    cod_eligible: bool


def _load_cod_cap_ngwee(service: ServiceRoleClient) -> int:
    response = (
        service.client.table("platform_config")
        .select("value")
        .eq("key", "cod_cap_ngwee")
        .maybe_single()
        .execute()
    )
    data = _extract_data(response)
    if isinstance(data, dict) and data.get("value") is not None:
        raw = data["value"]
        if isinstance(raw, int):
            return raw
        if isinstance(raw, str) and raw.isdigit():
            return int(raw)
    return DEFAULT_COD_CAP_NGEWEE


def _normalize_payer_number(value: str) -> str:
    digits = "".join(ch for ch in value if ch.isdigit())
    if value.strip().startswith("+"):
        return f"+{digits}"
    if digits.startswith("260"):
        return f"+{digits}"
    if len(digits) == 9:
        return f"+260{digits}"
    return value.strip()


def _is_valid_payer_number(value: str) -> bool:
    normalized = _normalize_payer_number(value)
    return PAYER_NUMBER_PATTERN.match(normalized) is not None


def derive_momo_rail_from_number(normalized: str) -> MomoRail:
    """Infer MTN vs Airtel from the Zambian mobile prefix (+26096/76 MTN, +26097/77 Airtel)."""
    if len(normalized) < 6:
        return "mtn"
    operator = normalized[4:6]
    if operator in {"97", "77"}:
        return "airtel"
    if operator in {"96", "76"}:
        return "mtn"
    return "airtel" if normalized[5] == "7" else "mtn"


def _is_gift_checkout(service: ServiceRoleClient, session_id: str) -> bool:
    try:
        response = (
            service.client.table("gift_details")
            .select("checkout_group_id")
            .eq("checkout_group_id", session_id)
            .limit(1)
            .execute()
        )
    except Exception:
        return False
    data = getattr(response, "data", None)
    return isinstance(data, list) and bool(data)


def _reject_cod_for_coupon_or_gift(
    service: ServiceRoleClient, session_id: str, group: dict[str, object]
) -> None:
    discount = group.get("discount_ngwee", 0)
    if isinstance(discount, int) and discount > 0:
        raise AppError(
            code="coupon.cod_not_allowed",
            message="Coupons need mobile money or card payment",
            http_status=422,
            details={"message_key": "checkout.coupon.errors.cod_not_allowed"},
        )
    if _is_gift_checkout(service, session_id):
        raise AppError(
            code="gift.cod_not_allowed",
            message="Gifts need mobile money or card payment",
            http_status=422,
            details={"message_key": "checkout.gift.errors.codNotAllowed"},
        )


def _session_totals(group: dict[str, object]) -> tuple[int, int, int]:
    subtotal_raw = group.get("subtotal_ngwee", 0)
    delivery_raw = group.get("delivery_fee_ngwee", 0)
    total_raw = group.get("total_ngwee", 0)
    subtotal = int(subtotal_raw) if isinstance(subtotal_raw, int) else 0
    delivery_fee = int(delivery_raw) if isinstance(delivery_raw, int) else 0
    total = int(total_raw) if isinstance(total_raw, int) else 0
    return subtotal, delivery_fee, total


def _validate_payment_method(
    *,
    method: PaymentMethod,
    rail: str | None,
    payer_number: str | None,
    total_ngwee: int,
    cod_cap_ngwee: int,
) -> tuple[MomoRail | None, str | None]:
    if method == "cod":
        if total_ngwee > cod_cap_ngwee:
            raise AppError(
                code="checkout.cod_ineligible",
                message="Cash on delivery is not available for orders above the limit",
                http_status=422,
                details={
                    "total_ngwee": total_ngwee,
                    "cod_cap_ngwee": cod_cap_ngwee,
                    "reason": "total_exceeds_cap",
                },
            )
        return None, None

    # Prepaid rails (momo/card) are only selectable while the payment gate is on;
    # a stale/cached client that posts a hidden method fails cleanly here.
    if method in ("momo", "card") and not payments_enabled():
        raise PaymentsDisabledError()

    if method == "card":
        return None, None

    if method == "momo":
        if rail is None:
            raise AppError(
                code="checkout.rail_required",
                message="Mobile money rail is required",
                http_status=422,
                details={"field": "rail"},
            )
        if rail == "zamtel":
            raise AppError(
                code="checkout.rail_not_allowed",
                message="Zamtel mobile money is not available yet",
                http_status=422,
                details={"rail": rail, "allowed_rails": sorted(ALLOWED_MOMO_RAILS)},
            )
        if rail not in ALLOWED_MOMO_RAILS:
            raise AppError(
                code="checkout.rail_not_allowed",
                message="Mobile money rail is not supported",
                http_status=422,
                details={"rail": rail, "allowed_rails": sorted(ALLOWED_MOMO_RAILS)},
            )
        if not payer_number:
            raise AppError(
                code="checkout.payer_number_required",
                message="Payer mobile number is required for mobile money",
                http_status=422,
                details={"field": "payer_number"},
            )
        normalized = _normalize_payer_number(payer_number)
        if not _is_valid_payer_number(normalized):
            raise AppError(
                code="checkout.invalid_payer_number",
                message="Enter a valid Zambian mobile number starting with +260",
                http_status=422,
                details={"field": "payer_number"},
            )
        if not rail_matches_number(normalized, rail):
            raise AppError(
                code="checkout.rail_number_mismatch",
                message="This number belongs to a different mobile money network",
                http_status=422,
                details={
                    "field": "rail",
                    "rail": rail,
                    "detected_rail": network_for_msisdn(normalized),
                },
            )
        validated_rail: MomoRail = "mtn" if rail == "mtn" else "airtel"
        return validated_rail, normalized

    raise AppError(
        code="checkout.invalid_payment_method",
        message="Payment method is not supported",
        http_status=422,
        details={"method": method},
    )


def _session_has_tickets(service: ServiceRoleClient, session_id: str) -> bool:
    """Unified checkout: event tickets in the session (they are prepaid only)."""
    response = (
        service.client.table("checkout_ticket_holds")
        .select("id")
        .eq("checkout_group_id", session_id)
        .limit(1)
        .execute()
    )
    data = getattr(response, "data", None)
    return isinstance(data, list) and len(data) > 0


def has_verified_phone(service: ServiceRoleClient, user_id: str) -> bool:
    """True when Supabase Auth has an SMS-confirmed phone for the user (fails closed)."""
    return lookup_confirmed_phone(service, user_id=user_id) is not None


def has_typed_contact_phone(service: ServiceRoleClient, session_id: str, user_id: str) -> bool:
    """True when this checkout holds a valid typed (unverified) Zambian contact number."""
    try:
        response = (
            service.client.table("checkout_groups")
            .select("contact_phone")
            .eq("id", session_id)
            .eq("customer_id", user_id)
            .maybe_single()
            .execute()
        )
    except Exception:
        logger.warning("typed contact phone lookup failed; treating as absent", exc_info=True)
        return False
    row = _extract_data(response)
    phone = row.get("contact_phone") if isinstance(row, dict) else None
    return isinstance(phone, str) and PAYER_NUMBER_PATTERN.match(phone) is not None


def cod_phone_ok(service: ServiceRoleClient, *, session_id: str, user_id: str) -> bool:
    """COD phone rule: SMS-verified phone, or (pilot flag on) a typed contact phone."""
    if has_verified_phone(service, user_id):
        return True
    # Both flags: the contact-phone flag is what lets a typed number be stored, so turning it
    # off must also stop an already-stored number from keeping COD alive.
    return (
        flag_enabled(service, COD_UNVERIFIED_PHONE_FLAG)
        and flag_enabled(service, UNVERIFIED_CONTACT_PHONE_FLAG)
        and has_typed_contact_phone(service, session_id, user_id)
    )


def require_verified_phone_for_cod(
    service: ServiceRoleClient, *, method: str, user_id: str, session_id: str
) -> None:
    """COD needs a verified phone, or (pilot flags on) a typed contact phone."""
    if method != "cod":
        return
    if not cod_phone_ok(service, session_id=session_id, user_id=user_id):
        raise AppError(
            code="checkout.cod_requires_verified_phone",
            message="Cash on delivery needs a verified phone number",
            http_status=422,
            details={"message_key": "checkout.payment.codNeedsVerifiedPhone", "field": "method"},
        )


def _reject_cod_for_tickets(method: str) -> None:
    if method == "cod":
        raise AppError(
            code="checkout.cod_not_allowed",
            message="Event tickets must be paid online",
            http_status=422,
            details={"message_key": "checkout.payment.codNotForTickets", "field": "method"},
        )


def _cod_unavailable_reason(
    service: ServiceRoleClient,
    *,
    session_id: str,
    user_id: str,
    total_ngwee: int,
    cod_cap_ngwee: int,
    discount_ngwee: int,
) -> CodUnavailableReason | None:
    """Why this checkout can't be paid in cash, or ``None`` when it can.

    Cash only while its switch is on, within the cap (D9), never for event tickets, and
    never for a discounted (coupon) or gift checkout: those are prepaid only.
    """
    if not cash_on_delivery_on(service):
        return "switched_off"
    if _session_has_tickets(service, session_id):
        return "tickets"
    if discount_ngwee != 0 or _is_gift_checkout(service, session_id):
        return "not_for_this_order"
    if total_ngwee > cod_cap_ngwee:
        return "over_limit"
    # Pilot: an unverified contact phone is fine for prepaid; COD needs a verified phone, or
    # a typed one while the cod_unverified_contact_phone flag is on (decision A, 11 Dec).
    if not cod_phone_ok(service, session_id=session_id, user_id=user_id):
        return "phone_not_confirmed"
    try:
        enforce_one_open_cod_order(
            service.client, customer_id=user_id, checkout_group_id=session_id
        )
    except Exception as exc:  # noqa: BLE001 - never blocks paying online; cash is hidden
        if isinstance(exc, AppError) and exc.code == "checkout.cod_open_order_limit":
            return "open_cash_order"
        logger.warning("checkout.cod_open_order_check_failed", exc_info=True)
        return "not_for_this_order"
    return None


@router.get("/steps/payment-options", response_model=PaymentOptionsResponse)
async def get_payment_options(
    session_id: str,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> PaymentOptionsResponse:
    _ensure_session_active(service, session_id, current_user.id)
    group = _fetch_checkout_group(service, session_id, current_user.id)
    subtotal, delivery_fee, total = _session_totals(group)
    cod_cap = _load_cod_cap_ngwee(service)
    discount_raw = group.get("discount_ngwee", 0)
    discount = discount_raw if isinstance(discount_raw, int) else 0
    coupon_code = group.get("coupon_code") if discount > 0 else None
    reason = _cod_unavailable_reason(
        service,
        session_id=session_id,
        user_id=current_user.id,
        total_ngwee=total,
        cod_cap_ngwee=cod_cap,
        discount_ngwee=discount,
    )
    cod_eligible = reason is None

    return PaymentOptionsResponse(
        session_id=session_id,
        subtotal_ngwee=subtotal,
        delivery_fee_ngwee=delivery_fee,
        total_ngwee=total,
        cod_cap_ngwee=cod_cap,
        cod_eligible=cod_eligible,
        cod_unavailable_reason=reason,
        cod_requires_verified_phone=reason == "phone_not_confirmed",
        discount_ngwee=discount,
        coupon_code=coupon_code if isinstance(coupon_code, str) else None,
        available_methods=available_payment_methods(cod_eligible=cod_eligible),
    )


@router.post("/steps/payment", response_model=PaymentMethodResponse)
async def validate_payment_method(
    body: PaymentMethodRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> PaymentMethodResponse:
    _ensure_session_active(service, body.session_id, current_user.id)
    group = _fetch_checkout_group(service, body.session_id, current_user.id)
    subtotal, delivery_fee, total = _session_totals(group)
    cod_cap = _load_cod_cap_ngwee(service)
    if body.method == "cod":
        # First, so a buyer who opened checkout before the switch went off is told why.
        require_cash_on_delivery(service)
        _reject_cod_for_coupon_or_gift(service, body.session_id, group)
        require_verified_phone_for_cod(
            service, method=body.method, user_id=current_user.id, session_id=body.session_id
        )
        # Pilot: one open cash order per account. Refuse here so the buyer is told before
        # the review step; order creation re-checks it inside the transaction.
        enforce_one_open_cod_order(
            service.client, customer_id=current_user.id, checkout_group_id=body.session_id
        )

    require_events_live_for_group(service, body.session_id)
    has_tickets = _session_has_tickets(service, body.session_id)
    if has_tickets:
        _reject_cod_for_tickets(body.method)
    rail_value = body.rail
    validated_rail, validated_payer = _validate_payment_method(
        method=body.method,
        rail=rail_value,
        payer_number=body.payer_number,
        total_ngwee=total,
        cod_cap_ngwee=cod_cap,
    )

    # Fire-and-forget funnel event (payment_start); server operational, consent-independent.
    # This step is the common payment-method entry for every rail (momo/card/cod).
    emit_payment_start_funnel(
        checkout_group_id=body.session_id,
        customer_id=current_user.id,
        snapshot={"method": body.method, "total_ngwee": total},
    )

    return PaymentMethodResponse(
        session_id=body.session_id,
        method=body.method,
        rail=validated_rail,
        payer_number=validated_payer,
        subtotal_ngwee=subtotal,
        delivery_fee_ngwee=delivery_fee,
        total_ngwee=total,
        cod_cap_ngwee=cod_cap,
        cod_eligible=cash_on_delivery_on(service) and total <= cod_cap and not has_tickets,
    )
