"""Card payments via Lenco hosted widget — session create and server-verified return."""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Protocol
from uuid import uuid4

from app.core.auth import CurrentUser, get_current_user
from app.core.ratelimit_policies import enforce_registered_policy
from app.deps import get_supabase_client
from app.errors import AppError
from app.schemas.base import StrictModel
from app.services.identity import lookup_user_email
from app.services.payments.base import (
    PaymentProviderError,
    PaymentStrategy,
    ProviderOutcome,
    QueryStatusRequest,
)
from app.services.payments.bearer import (
    RAW_BEARER_KEY,
    CollectionFeeBearer,
    get_collection_fee_bearer,
    normalize_bearer,
    normalize_observation_amount,
    resolve_collection_bearer,
)
from app.services.payments.fees import fee_fields_from_provider_raw
from app.services.payments.initiate import (
    claim_payment_attempt,
    require_card_payments_enabled,
    require_payments_enabled,
)
from app.services.payments.lenco.config import LencoEnvironment, get_lenco_environment
from app.services.payments.money import ngwee_to_major_str
from app.services.payments.references import make_order_reference
from app.services.payments.registry import LENCO_PROVIDER
from app.services.payments.registry import get as get_payment_strategy
from app.services.payments.state import (
    SYSTEM_ACTOR_ID,
    PaymentEvent,
    PaymentObservationMismatch,
    PaymentStatus,
    apply_payment_status,
    collection_observation_from_query,
    lenco_collection_status_to_payment_status,
    lenco_webhook_event_to_payment_status,
    release_checkout_for_retry,
    transition_payment,
    validate_query_collection_observation,
    validate_webhook_collection_observation,
)
from fastapi import APIRouter, Depends
from pydantic import Field

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/payments/card",
    tags=["payments-card"],
    dependencies=[Depends(enforce_registered_policy)],
)

WIDGET_SCRIPT_PROD = "https://pay.lenco.co/js/v1/inline.js"
WIDGET_SCRIPT_SANDBOX = "https://pay.sandbox.lenco.co/js/v1/inline.js"

ClientReturnStatus = Literal["success", "failed", "closed", "pending"]


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


class CreateCardSessionRequest(StrictModel):
    checkout_group_id: str = Field(min_length=1)


class WidgetCustomerOut(StrictModel):
    email: str
    first_name: str
    last_name: str
    phone: str


class CreateCardSessionResponse(StrictModel):
    payment_id: str
    checkout_group_id: str
    reference: str
    amount_major: str
    currency: str = "ZMW"
    amount_ngwee: int
    widget_script_url: str
    customer: WidgetCustomerOut
    service_job_id: str | None = None
    # Passed to LencoPay.getPaid({bearer}); "customer" = payer pays Lenco's fee.
    bearer: CollectionFeeBearer


class VerifyCardReturnRequest(StrictModel):
    client_status: ClientReturnStatus = "pending"


class VerifyCardReturnResponse(StrictModel):
    payment_id: str
    checkout_group_id: str
    status: str
    verified: bool
    order_confirmed: bool
    held: bool = False
    retry_checkout: bool = False


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return None


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


def _widget_script_url() -> str:
    if get_lenco_environment() == LencoEnvironment.SANDBOX:
        return WIDGET_SCRIPT_SANDBOX
    return WIDGET_SCRIPT_PROD


def _load_checkout_group(
    service_client: ServiceRoleClient,
    *,
    checkout_group_id: str,
    customer_id: str,
) -> dict[str, Any]:
    response = (
        service_client.client.table("checkout_groups")
        .select("id, customer_id, total_ngwee, status")
        .eq("id", checkout_group_id)
        .eq("customer_id", customer_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        raise AppError(
            code="not_found",
            message="Checkout session not found",
            http_status=404,
        )
    return row


def _load_payment(
    service_client: ServiceRoleClient,
    *,
    payment_id: str,
) -> dict[str, Any]:
    response = (
        service_client.client.table("payments")
        .select("id, checkout_group_id, status, lenco_reference, amount_ngwee, rail, provider, raw")
        .eq("id", payment_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        raise AppError(code="not_found", message="Payment not found", http_status=404)
    return row


def _load_customer_profile(
    service_client: ServiceRoleClient,
    *,
    customer_id: str,
) -> dict[str, Any]:
    # profiles has no email column (email lives in auth.users) and the name
    # column is display_name — select only what actually exists.
    response = (
        service_client.client.table("profiles")
        .select("id, phone, display_name")
        .eq("id", customer_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        raise AppError(
            code="not_found",
            message="Customer profile not found",
            http_status=404,
        )
    return row


def _split_name(display_name: str | None) -> tuple[str, str]:
    if not display_name or not display_name.strip():
        return "Customer", "Convergeo"
    parts = display_name.strip().split()
    if len(parts) == 1:
        return parts[0], "Customer"
    return parts[0], " ".join(parts[1:])


_CONTACT_PHONE_PATTERN = re.compile(r"^\+260(7|9)\d{8}$")


def _group_contact_phone(
    service_client: ServiceRoleClient,
    *,
    checkout_group_id: str,
) -> str | None:
    """The number typed at checkout (unverified, kept on the checkout group only).

    Used only to fill the card widget's phone when the profile has none. It is never written
    to ``profiles.phone`` and nothing that moves money (refunds) reads it. A failed lookup
    counts as "no number": the caller then answers exactly as before.
    """
    try:
        response = (
            service_client.client.table("checkout_groups")
            .select("contact_phone")
            .eq("id", checkout_group_id)
            .maybe_single()
            .execute()
        )
    except Exception as exc:
        logger.warning(
            "card widget contact phone lookup failed",
            extra={"error_type": type(exc).__name__, "checkout_group_id": checkout_group_id},
        )
        return None
    row = _single_row(response)
    phone = row.get("contact_phone") if row else None
    if isinstance(phone, str) and _CONTACT_PHONE_PATTERN.match(phone.strip()):
        return phone.strip()
    return None


def _widget_customer(
    profile: dict[str, Any],
    *,
    email: str | None,
    fallback_phone: str | None = None,
) -> WidgetCustomerOut:
    # email is resolved from auth.users (not profiles) by the caller.
    phone = profile.get("phone")
    if not isinstance(phone, str) or not phone.strip():
        # No profile phone (pilot: typed, unverified contact number): use the checkout's.
        phone = fallback_phone
    if not isinstance(email, str) or not email.strip():
        raise AppError(
            code="checkout.profile_incomplete",
            message="An email address is required for card payment",
            http_status=422,
            details={"field": "email"},
        )
    if not isinstance(phone, str) or not phone.strip():
        raise AppError(
            code="checkout.profile_incomplete",
            message="A phone number is required for card payment",
            http_status=422,
            details={"field": "phone"},
        )
    first_name, last_name = _split_name(
        profile.get("display_name") if isinstance(profile.get("display_name"), str) else None
    )
    return WidgetCustomerOut(
        email=email.strip(),
        first_name=first_name,
        last_name=last_name,
        phone=phone.strip(),
    )


def _webhook_indicates_success(raw: dict[str, Any]) -> bool:
    event_name = str(raw.get("event", ""))
    if not event_name.startswith("collection."):
        return False
    mapped = lenco_webhook_event_to_payment_status(event_name)
    if mapped == PaymentStatus.SUCCESS:
        return True
    data = raw.get("data")
    if isinstance(data, dict):
        status = data.get("status")
        if isinstance(status, str):
            return lenco_collection_status_to_payment_status(status) == PaymentStatus.SUCCESS
    return False


def _find_success_webhook(
    service_client: ServiceRoleClient,
    *,
    payment_id: str,
    reference: str,
) -> dict[str, Any] | None:
    response = (
        service_client.client.table("webhook_events")
        .select("id, provider, event_id, raw, processed_at")
        .eq("provider", "lenco")
        .order("created_at", desc=True)
        .execute()
    )
    for row in _rows(response):
        raw = row.get("raw")
        if not isinstance(raw, dict):
            continue
        data = raw.get("data")
        if not isinstance(data, dict):
            continue
        row_reference = data.get("reference")
        if row_reference != reference:
            continue
        if _webhook_indicates_success(raw):
            validate_webhook_collection_observation(
                service_client,
                payment_id=payment_id,
                data=data,
            )
            return row
    return None


def _patch_payment_raw(
    service_client: ServiceRoleClient,
    *,
    payment_id: str,
    patch: dict[str, Any],
) -> None:
    payment = _load_payment(service_client, payment_id=payment_id)
    existing = payment.get("raw")
    merged: dict[str, Any] = dict(existing) if isinstance(existing, dict) else {}
    merged.update(patch)
    service_client.client.table("payments").update({"raw": merged}).eq("id", payment_id).execute()


def _hold_payment_mismatch(
    service_client: ServiceRoleClient,
    *,
    payment_id: str,
    lenco_reference: str,
    reason: str,
    lenco_status: str | None,
    detail: str | None = None,
) -> None:
    logger.error(
        "Card payment verification mismatch — payment held",
        extra={
            "alert": "card_payment_verification_mismatch",
            "payment_id": payment_id,
            "lenco_reference": lenco_reference,
            "reason": reason,
            "detail": detail,
            "lenco_status": lenco_status,
        },
    )
    hold: dict[str, Any] = {
        "reason": reason,
        "at": datetime.now(UTC).isoformat(),
        "lenco_status": lenco_status,
    }
    if detail is not None:
        hold["detail"] = detail
    _patch_payment_raw(
        service_client,
        payment_id=payment_id,
        patch={"hold": hold},
    )


def _mark_fulfilled(
    service_client: ServiceRoleClient,
    *,
    payment_id: str,
    note: str,
) -> None:
    _patch_payment_raw(
        service_client,
        payment_id=payment_id,
        patch={
            "fulfilled_at": datetime.now(UTC).isoformat(),
            "fulfilment_note": note,
        },
    )


async def _query_lenco_status(
    strategy: PaymentStrategy,
    *,
    service_client: ServiceRoleClient,
    payment_id: str,
    reference: str,
) -> PaymentStatus | None:
    result = await strategy.query_status(QueryStatusRequest(reference=reference))
    validate_query_collection_observation(
        service_client,
        payment_id=payment_id,
        result=result,
    )
    return lenco_collection_status_to_payment_status(result.status)


def _ensure_card_payment_owned(
    payment: dict[str, Any],
    *,
    customer_id: str,
    service_client: ServiceRoleClient,
) -> None:
    if str(payment.get("rail")) != "card":
        raise AppError(
            code="payment_invalid_rail",
            message="Payment is not a card payment",
            http_status=409,
            details={"rail": payment.get("rail")},
        )
    _load_checkout_group(
        service_client,
        checkout_group_id=str(payment["checkout_group_id"]),
        customer_id=customer_id,
    )


async def verify_card_payment_return(
    service_client: ServiceRoleClient,
    *,
    payment_id: str,
    customer_id: str,
    client_status: ClientReturnStatus,
    strategy: PaymentStrategy | None = None,
) -> VerifyCardReturnResponse:
    """Server-side verify before fulfilment — Lenco status query + webhook cross-check."""
    payment = _load_payment(service_client, payment_id=payment_id)
    _ensure_card_payment_owned(payment, customer_id=customer_id, service_client=service_client)

    checkout_group_id = str(payment["checkout_group_id"])
    lenco_reference = str(payment["lenco_reference"])
    current_status = PaymentStatus(str(payment["status"]))

    provider = strategy or get_payment_strategy(str(payment.get("provider", LENCO_PROVIDER)))
    try:
        query_result = await provider.query_status(QueryStatusRequest(reference=lenco_reference))
        if query_result.outcome == ProviderOutcome.NOT_FOUND:
            return VerifyCardReturnResponse(
                payment_id=payment_id,
                checkout_group_id=checkout_group_id,
                status=current_status.value,
                verified=False,
                order_confirmed=False,
                held=True,
            )
        validate_query_collection_observation(
            service_client, payment_id=payment_id, result=query_result
        )
        lenco_status = lenco_collection_status_to_payment_status(query_result.status)
        _find_success_webhook(
            service_client,
            payment_id=payment_id,
            reference=lenco_reference,
        )
    except PaymentProviderError:
        return VerifyCardReturnResponse(
            payment_id=payment_id,
            checkout_group_id=checkout_group_id,
            status=current_status.value,
            verified=False,
            order_confirmed=False,
            held=True,
        )
    except PaymentObservationMismatch as exc:
        _hold_payment_mismatch(
            service_client,
            payment_id=payment_id,
            lenco_reference=lenco_reference,
            # C3 (#759): one hold vocabulary across card, webhook, poller, sweeper.
            reason="provider_amount_mismatch",
            detail=str(exc.details.get("reason", "provider_observation")),
            lenco_status=None,
        )
        return VerifyCardReturnResponse(
            payment_id=payment_id,
            checkout_group_id=checkout_group_id,
            status=current_status.value,
            verified=False,
            order_confirmed=False,
            held=True,
        )
    if client_status == "success" and lenco_status != PaymentStatus.SUCCESS:
        _hold_payment_mismatch(
            service_client,
            payment_id=payment_id,
            lenco_reference=lenco_reference,
            reason="client_claimed_success_lenco_mismatch",
            lenco_status=lenco_status.value if lenco_status is not None else None,
        )
        return VerifyCardReturnResponse(
            payment_id=payment_id,
            checkout_group_id=checkout_group_id,
            status=current_status.value,
            verified=False,
            order_confirmed=False,
            held=True,
        )

    if lenco_status == PaymentStatus.SUCCESS:
        outcome = apply_payment_status(
            service_client,
            payment_id=payment_id,
            incoming_status=PaymentStatus.SUCCESS,
            actor_id=SYSTEM_ACTOR_ID,
            note="Card payment verified via Lenco status query and webhook cross-check",
            observation=collection_observation_from_query(query_result, source="card_return"),
            provider_fee=fee_fields_from_provider_raw(query_result.raw)[0],
            provider_bearer=fee_fields_from_provider_raw(query_result.raw)[1],
        )
        if outcome is not None:
            _mark_fulfilled(
                service_client,
                payment_id=payment_id,
                note="Card payment fulfilled after server verification",
            )
        else:
            settled = _load_payment(service_client, payment_id=payment_id)
            settled_status = PaymentStatus(str(settled["status"]))
            receipt = _single_row(
                service_client.client.table("payment_collection_receipts")
                .select("receipt_identity")
                .eq("payment_id", payment_id)
                .maybe_single()
                .execute()
            )
            identity = (receipt or {}).get("receipt_identity", {})
            fee_raw, bearer_raw = fee_fields_from_provider_raw(query_result.raw)
            verified_identity = (
                normalize_observation_amount(
                    collection_observation_from_query(query_result, source="card_return"),
                    expected_ngwee=int(settled["amount_ngwee"]),
                    fee=fee_raw,
                    bearer=resolve_collection_bearer(bearer_raw, settled.get("raw") or {}),
                )
                or {}
            )
            if (
                identity.get("merchant_reference") != query_result.reference
                or identity.get("provider_reference")
                != (query_result.provider_reference or query_result.reference)
                or identity.get("amount_ngwee") != verified_identity["amount_ngwee"]
                or identity.get("currency") != "ZMW"
            ):
                return VerifyCardReturnResponse(
                    payment_id=payment_id,
                    checkout_group_id=checkout_group_id,
                    status=settled_status.value,
                    verified=False,
                    order_confirmed=False,
                    held=True,
                )
            return VerifyCardReturnResponse(
                payment_id=payment_id,
                checkout_group_id=checkout_group_id,
                status=settled_status.value,
                verified=settled_status == PaymentStatus.SUCCESS,
                order_confirmed=settled_status == PaymentStatus.SUCCESS,
                held=settled_status != PaymentStatus.SUCCESS,
            )
        return VerifyCardReturnResponse(
            payment_id=payment_id,
            checkout_group_id=checkout_group_id,
            status=PaymentStatus.SUCCESS.value,
            verified=True,
            order_confirmed=True,
        )

    if lenco_status in {PaymentStatus.FAILED, PaymentStatus.EXPIRED}:
        target = lenco_status or PaymentStatus.FAILED
        if target not in {PaymentStatus.FAILED, PaymentStatus.EXPIRED}:
            target = PaymentStatus.FAILED
        apply_payment_status(
            service_client,
            payment_id=payment_id,
            incoming_status=target,
            actor_id=SYSTEM_ACTOR_ID,
            note="Canonical provider query reported failed",
            observation=collection_observation_from_query(query_result, source="card_return"),
        )
        release_checkout_for_retry(
            service_client,
            checkout_group_id=checkout_group_id,
            actor_id=SYSTEM_ACTOR_ID,
            note="Card payment failed — checkout released for retry",
        )
        return VerifyCardReturnResponse(
            payment_id=payment_id,
            checkout_group_id=checkout_group_id,
            status=target.value,
            verified=False,
            order_confirmed=False,
            retry_checkout=True,
        )

    return VerifyCardReturnResponse(
        payment_id=payment_id,
        checkout_group_id=checkout_group_id,
        status=current_status.value,
        verified=False,
        order_confirmed=False,
    )


async def create_card_widget_session(
    service_client: ServiceRoleClient,
    *,
    checkout_group_id: str,
    customer_id: str,
    actor_id: str,
) -> CreateCardSessionResponse:
    """Create a card payment row and return Lenco widget session parameters."""
    require_payments_enabled(rail="card", reference=checkout_group_id)
    # New sessions only (orders, service deposits and tickets all start here). A card payment
    # already started keeps resuming, verifying and settling through the other routes.
    require_card_payments_enabled(reference=checkout_group_id)
    group = _load_checkout_group(
        service_client,
        checkout_group_id=checkout_group_id,
        customer_id=customer_id,
    )
    group_status = str(group.get("status", ""))
    if group_status != "pending":
        raise AppError(
            code="checkout.reservation_expired",
            message="Your reservation has expired",
            http_status=410,
        )

    total_raw = group.get("total_ngwee")
    if not isinstance(total_raw, int) or total_raw <= 0:
        raise AppError(
            code="validation_error",
            message="Checkout total is invalid",
            http_status=422,
        )

    profile = _load_customer_profile(service_client, customer_id=customer_id)
    email = lookup_user_email(service_client, user_id=customer_id)
    customer = _widget_customer(
        profile,
        email=email,
        fallback_phone=_group_contact_phone(service_client, checkout_group_id=checkout_group_id),
    )
    # Resolve before claiming: an invalid bearer config must not leave a claimed row.
    bearer = get_collection_fee_bearer()

    payment_id = str(uuid4())
    # Salt with this attempt's payment_id so a retried card session on the same
    # checkout group gets a distinct reference (no UNIQUE lenco_reference clash).
    lenco_reference = make_order_reference(checkout_group_id, attempt=payment_id)
    amount_major = ngwee_to_major_str(total_raw)

    insert_row: dict[str, Any] = {
        "id": payment_id,
        "checkout_group_id": checkout_group_id,
        "provider": LENCO_PROVIDER,
        "rail": "card",
        "lenco_reference": lenco_reference,
        "amount_ngwee": total_raw,
        "status": PaymentStatus.INITIATED.value,
        "raw": {
            "widget": {
                "script_url": _widget_script_url(),
                "created_at": datetime.now(UTC).isoformat(),
            },
            RAW_BEARER_KEY: bearer,
        },
    }
    claim_payment_attempt(
        service_client,
        checkout_group_id=checkout_group_id,
        actor_id=actor_id,
        payment_id=payment_id,
        rail="card",
        reference=lenco_reference,
        raw=insert_row["raw"],
    )

    transition_payment(
        service_client,
        payment_id=payment_id,
        event=PaymentEvent.USSD_PUSHED,
        actor_id=actor_id,
        note="Lenco card widget session created",
    )

    return CreateCardSessionResponse(
        payment_id=payment_id,
        checkout_group_id=checkout_group_id,
        reference=lenco_reference,
        amount_major=amount_major,
        amount_ngwee=total_raw,
        widget_script_url=_widget_script_url(),
        customer=customer,
        bearer=bearer,
    )


@router.post("/session", response_model=CreateCardSessionResponse)
async def create_card_session(
    body: CreateCardSessionRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> CreateCardSessionResponse:
    return await create_card_widget_session(
        service_client,
        checkout_group_id=body.checkout_group_id,
        customer_id=current_user.id,
        actor_id=current_user.id,
    )


@router.get("/{payment_id}/session", response_model=CreateCardSessionResponse)
async def get_card_session(
    payment_id: str,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> CreateCardSessionResponse:
    """Return widget parameters for an existing in-flight card payment."""
    payment = _load_payment(service_client, payment_id=payment_id)
    _ensure_card_payment_owned(payment, customer_id=current_user.id, service_client=service_client)
    claim_payment_attempt(
        service_client,
        checkout_group_id=str(payment["checkout_group_id"]),
        actor_id=current_user.id,
        payment_id=payment_id,
        rail="card",
        reference=str(payment["lenco_reference"]),
        raw={},
        resume=True,
    )
    profile = _load_customer_profile(service_client, customer_id=current_user.id)
    email = lookup_user_email(service_client, user_id=current_user.id)
    customer = _widget_customer(
        profile,
        email=email,
        fallback_phone=_group_contact_phone(
            service_client, checkout_group_id=str(payment["checkout_group_id"])
        ),
    )
    amount_ngwee = int(payment["amount_ngwee"])
    obligation = _single_row(
        service_client.client.table("service_payment_obligations")
        .select("job_id")
        .eq("checkout_group_id", payment["checkout_group_id"])
        .maybe_single()
        .execute()
    )
    return CreateCardSessionResponse(
        payment_id=payment_id,
        checkout_group_id=str(payment["checkout_group_id"]),
        reference=str(payment["lenco_reference"]),
        amount_major=ngwee_to_major_str(amount_ngwee),
        amount_ngwee=amount_ngwee,
        widget_script_url=_widget_script_url(),
        service_job_id=str(obligation["job_id"]) if obligation else None,
        customer=customer,
        # Resume with the bearer this attempt was created with (legacy rows: config).
        bearer=normalize_bearer((payment.get("raw") or {}).get(RAW_BEARER_KEY))
        or get_collection_fee_bearer(),
    )


@router.post("/{payment_id}/verify", response_model=VerifyCardReturnResponse)
async def verify_card_return(
    payment_id: str,
    body: VerifyCardReturnRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> VerifyCardReturnResponse:
    return await verify_card_payment_return(
        service_client,
        payment_id=payment_id,
        customer_id=current_user.id,
        client_status=body.client_status,
    )
