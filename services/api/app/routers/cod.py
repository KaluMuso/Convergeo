"""COD collection confirmation — vendor and admin scoped."""

from __future__ import annotations

from typing import Annotated, Any, Protocol
from uuid import UUID

from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
from app.core.auth import CurrentUser, require_role
from app.core.ratelimit_policies import enforce_registered_policy
from app.deps import get_supabase_client
from app.errors import AppError
from app.schemas.base import StrictModel
from app.services.branches.context import scope_owner_vendor_query
from app.services.orders.cod_phone_confirm import confirm_cod_phone
from app.services.orders.cod_strikes import (
    StrikeKind,
    list_cod_strikes,
    record_cod_strike,
    reset_cod_strike,
)
from app.services.orders.state import ActorRole, OrderTransitionError
from app.services.payments.cod import (
    CodError,
    confirm_cod_collection,
    refuse_cod_collection,
)
from fastapi import APIRouter, Depends, Query
from pydantic import Field

router = APIRouter(tags=["cod"], dependencies=[Depends(enforce_registered_policy)])


class _ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


class CodNoteRequest(StrictModel):
    note: str = Field(min_length=1, max_length=2000)


class CodCollectionResponse(StrictModel):
    order_id: str
    collectable_ngwee: int
    commission_ngwee: int
    net_vendor_ngwee: int
    transaction_ids: list[str]
    idempotent_replay: bool


class CodRefusalResponse(StrictModel):
    order_id: str
    collectable_ngwee: int
    reversal_transaction_id: str
    from_status: str
    to_status: str
    idempotent_replay: bool


class CodPhoneConfirmResponse(StrictModel):
    order_id: str
    cod_phone_confirmed_at: str
    cod_phone_confirmed_by: str | None
    idempotent_replay: bool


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
    if isinstance(data, dict):
        return [data]
    return []


def _load_vendor_for_owner(
    service_client: _ServiceRoleClient,
    owner_user_id: str,
    order_vendor_id: str | None = None,
) -> dict[str, Any]:
    """Return the owner's shop that is acting on a cash collection.

    An owner of several shops that sends no ``X-Vendor-Branch`` header matches more than
    one ``vendors`` row, so ``maybe_single()`` raised a postgrest 406 and the request
    ended as a 500 (#1959, same as #1818). Read the rows instead and, when the order's
    shop is one of them, act as that shop. Without a matching shop the caller gets a
    clear 400, or a 403 from ``_assert_vendor_owns_order`` when the order is not theirs.
    The ownership check on the order is unchanged.
    """
    response = scope_owner_vendor_query(
        service_client.client.table("vendors")
        .select("id, owner_user_id")
        .eq("owner_user_id", owner_user_id)
    ).execute()
    rows = _rows(response)
    if not rows:
        raise AppError(
            code="forbidden",
            message="Authenticated user does not own a vendor profile",
            http_status=403,
        )
    if len(rows) == 1:
        return rows[0]
    if order_vendor_id is not None:
        for row in rows:
            if str(row.get("id")) == order_vendor_id:
                return row
        # None of the owner's shops matches: _assert_vendor_owns_order answers 403.
        return rows[0]
    raise AppError(
        code="validation_error",
        message="Choose which shop you are acting for",
        http_status=400,
        details={"message_key": "vendor.errors.branch_required"},
    )


def _load_order_vendor_id(service_client: _ServiceRoleClient, order_id: str) -> str:
    response = (
        service_client.client.table("orders")
        .select("id, vendor_id")
        .eq("id", order_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        raise AppError(code="not_found", message="Order not found", http_status=404)
    vendor_id = row.get("vendor_id")
    if not isinstance(vendor_id, str):
        raise AppError(
            code="internal_error",
            message="Order vendor_id missing",
            http_status=500,
        )
    return vendor_id


def _assert_vendor_owns_order(*, vendor_id: str, order_vendor_id: str) -> None:
    if vendor_id != order_vendor_id:
        raise AppError(
            code="forbidden",
            message="Vendor may only act on their own orders",
            http_status=403,
        )


def _map_cod_error(exc: CodError) -> AppError:
    return AppError(
        code=exc.code,
        message=exc.message,
        http_status=exc.http_status,
        details=exc.details,
    )


vendor_router = APIRouter(prefix="/vendor/orders", tags=["vendor-cod"])


@vendor_router.post("/{order_id}/cod/confirm-collection", response_model=CodCollectionResponse)
def vendor_confirm_cod_collection(
    order_id: str,
    body: CodNoteRequest,
    user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> CodCollectionResponse:
    order_vendor_id = _load_order_vendor_id(service_client, order_id)
    vendor = _load_vendor_for_owner(service_client, user.id, order_vendor_id=order_vendor_id)
    _assert_vendor_owns_order(vendor_id=str(vendor["id"]), order_vendor_id=order_vendor_id)

    try:
        # Pickup only: the vendor took the cash at its counter. Delivery COD is
        # collected by the platform's rider and refused here (admin-only).
        result = confirm_cod_collection(
            order_id=order_id,
            actor_id=user.id,
            note=body.note,
            actor_role=ActorRole.VENDOR,
        )
    except CodError as exc:
        raise _map_cod_error(exc) from exc
    except OrderTransitionError as exc:
        raise AppError(
            code=exc.code,
            message=exc.message,
            http_status=exc.http_status,
            details=exc.details,
        ) from exc

    return CodCollectionResponse(
        order_id=result.order_id,
        collectable_ngwee=result.collectable_ngwee,
        commission_ngwee=result.commission_ngwee,
        net_vendor_ngwee=result.net_vendor_ngwee,
        transaction_ids=list(result.transaction_ids),
        idempotent_replay=not result.created,
    )


@vendor_router.post("/{order_id}/cod/refuse-collection", response_model=CodRefusalResponse)
def vendor_refuse_cod_collection(
    order_id: str,
    body: CodNoteRequest,
    user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> CodRefusalResponse:
    order_vendor_id = _load_order_vendor_id(service_client, order_id)
    vendor = _load_vendor_for_owner(service_client, user.id, order_vendor_id=order_vendor_id)
    _assert_vendor_owns_order(vendor_id=str(vendor["id"]), order_vendor_id=order_vendor_id)

    try:
        result = refuse_cod_collection(
            order_id=order_id,
            actor_role=ActorRole.VENDOR,
            actor_id=user.id,
            note=body.note,
        )
    except CodError as exc:
        raise _map_cod_error(exc) from exc
    except OrderTransitionError as exc:
        raise AppError(
            code=exc.code,
            message=exc.message,
            http_status=exc.http_status,
            details=exc.details,
        ) from exc

    return CodRefusalResponse(
        order_id=result.order_id,
        collectable_ngwee=result.collectable_ngwee,
        reversal_transaction_id=result.reversal_transaction_id,
        from_status=result.from_status,
        to_status=result.to_status,
        idempotent_replay=not result.created,
    )


admin_router = APIRouter(prefix="/admin/orders", tags=["admin-cod"])


@admin_router.post("/{order_id}/cod/confirm-collection", response_model=CodCollectionResponse)
def admin_confirm_cod_collection(
    order_id: str,
    body: CodNoteRequest,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> CodCollectionResponse:
    try:
        result = confirm_cod_collection(
            order_id=order_id,
            actor_id=user.id,
            note=body.note,
            actor_role=ActorRole.ADMIN,
        )
    except CodError as exc:
        raise _map_cod_error(exc) from exc
    except OrderTransitionError as exc:
        raise AppError(
            code=exc.code,
            message=exc.message,
            http_status=exc.http_status,
            details=exc.details,
        ) from exc

    # The ledger legs and the order transition are booked as SYSTEM, so without this
    # row nothing ties the administrator to the cash confirmation. Recorded after the
    # money has posted; a failed insert returns 500 and the idempotent retry records it.
    recorder.record(
        action="admin.cod.confirm_collection",
        entity_type="order",
        entity_id=result.order_id,
        before=None,
        after={
            "collectable_ngwee": result.collectable_ngwee,
            "commission_ngwee": result.commission_ngwee,
            "net_vendor_ngwee": result.net_vendor_ngwee,
            "transaction_ids": list(result.transaction_ids),
            "idempotent_replay": not result.created,
            "note": body.note,
        },
    )
    return CodCollectionResponse(
        order_id=result.order_id,
        collectable_ngwee=result.collectable_ngwee,
        commission_ngwee=result.commission_ngwee,
        net_vendor_ngwee=result.net_vendor_ngwee,
        transaction_ids=list(result.transaction_ids),
        idempotent_replay=not result.created,
    )


@admin_router.post("/{order_id}/cod/confirm-phone", response_model=CodPhoneConfirmResponse)
def admin_confirm_cod_phone(
    order_id: str,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> CodPhoneConfirmResponse:
    result = confirm_cod_phone(service, order_id=order_id, actor_id=user.id, actor_roles=user.roles)
    recorder.record(
        action="admin.cod.confirm_phone",
        entity_type="order",
        entity_id=result["order_id"],
        before=None,
        after={
            "cod_phone_confirmed_at": result["cod_phone_confirmed_at"],
            "cod_phone_confirmed_by": result.get("cod_phone_confirmed_by"),
            "idempotent_replay": result["idempotent_replay"],
        },
    )
    confirmed_by = result.get("cod_phone_confirmed_by")
    return CodPhoneConfirmResponse(
        order_id=str(result["order_id"]),
        cod_phone_confirmed_at=str(result["cod_phone_confirmed_at"]),
        cod_phone_confirmed_by=str(confirmed_by) if confirmed_by is not None else None,
        idempotent_replay=bool(result["idempotent_replay"]),
    )


@admin_router.post("/{order_id}/cod/refuse-collection", response_model=CodRefusalResponse)
def admin_refuse_cod_collection(
    order_id: str,
    body: CodNoteRequest,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> CodRefusalResponse:
    try:
        result = refuse_cod_collection(
            order_id=order_id,
            actor_role=ActorRole.ADMIN,
            actor_id=user.id,
            note=body.note,
        )
    except CodError as exc:
        raise _map_cod_error(exc) from exc
    except OrderTransitionError as exc:
        raise AppError(
            code=exc.code,
            message=exc.message,
            http_status=exc.http_status,
            details=exc.details,
        ) from exc

    recorder.record(
        action="admin.cod.refuse_collection",
        entity_type="order",
        entity_id=result.order_id,
        before={"status": result.from_status},
        after={
            "status": result.to_status,
            "collectable_ngwee": result.collectable_ngwee,
            "reversal_transaction_id": result.reversal_transaction_id,
            "idempotent_replay": not result.created,
            "note": body.note,
        },
    )
    return CodRefusalResponse(
        order_id=result.order_id,
        collectable_ngwee=result.collectable_ngwee,
        reversal_transaction_id=result.reversal_transaction_id,
        from_status=result.from_status,
        to_status=result.to_status,
        idempotent_replay=not result.created,
    )


class CodStrikeRequest(StrictModel):
    kind: StrikeKind
    note: str = Field(min_length=1, max_length=2000)


class CodStrikeResponse(StrictModel):
    order_id: str
    strike_id: str


class CodStrikeResetRequest(StrictModel):
    reason: str = Field(min_length=1, max_length=1000)


class CodStrikeResetResponse(StrictModel):
    strike_id: str
    reset: bool


@admin_router.post("/{order_id}/cod/strike", response_model=CodStrikeResponse)
def admin_record_cod_strike(
    order_id: str,
    body: CodStrikeRequest,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> CodStrikeResponse:
    """Count a cash refusal or no-show. Courier-fault is not a kind and never counts."""
    strike_id = record_cod_strike(
        order_id=order_id, kind=body.kind, note=body.note, actor_id=user.id
    )
    recorder.mark_recorded()  # the DB function wrote the audit_log row in its transaction
    return CodStrikeResponse(order_id=order_id, strike_id=strike_id)


strike_admin_router = APIRouter(prefix="/admin/cod-strikes", tags=["admin-cod"])


class CodStrikeOut(StrictModel):
    id: str
    order_id: str
    customer_id: str
    kind: StrikeKind
    note: str
    created_by: str
    created_at: str
    reset_at: str | None
    reset_by: str | None
    reset_reason: str | None


class CodStrikeListResponse(StrictModel):
    strikes: list[CodStrikeOut]


@strike_admin_router.get("", response_model=CodStrikeListResponse)
def admin_list_cod_strikes(
    _user: Annotated[CurrentUser, Depends(require_role("superadmin"))],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
    active_only: bool = True,
    order_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> CodStrikeListResponse:
    """The strikes a superadmin can clear. Superadmin only, like the reset itself."""
    rows = list_cod_strikes(
        service_client.client,
        active_only=active_only,
        order_id=str(order_id) if order_id else None,
        limit=limit,
        offset=offset,
    )
    return CodStrikeListResponse(strikes=[CodStrikeOut(**row) for row in rows])


@strike_admin_router.post("/{strike_id}/reset", response_model=CodStrikeResetResponse)
def admin_reset_cod_strike(
    strike_id: str,
    body: CodStrikeResetRequest,
    user: Annotated[CurrentUser, Depends(require_role("superadmin"))],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> CodStrikeResetResponse:
    """Clear one strike once; superadmin only, and a written reason is mandatory."""
    reset_cod_strike(strike_id=strike_id, reason=body.reason, actor_id=user.id)
    recorder.mark_recorded()
    return CodStrikeResetResponse(strike_id=strike_id, reset=True)


router.include_router(vendor_router)
router.include_router(admin_router)
router.include_router(strike_admin_router)
