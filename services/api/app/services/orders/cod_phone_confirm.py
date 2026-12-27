"""Pre-dispatch COD phone confirmation (ops gate; no ledger)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Protocol

from app.errors import AppError


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


def require_cod_phone_confirmed_for_dispatch(order: dict[str, Any]) -> None:
    """Raise when a COD order has not been confirmed by phone before dispatch."""
    if not bool(order.get("cod")):
        return
    if order.get("cod_phone_confirmed_at"):
        return
    raise AppError(
        code="cod_phone_confirm_required",
        message="Confirm this COD order by phone before dispatch",
        http_status=409,
        details={"message_key": "admin.orders.codPhoneConfirm.required"},
    )


def confirm_cod_phone(
    service: ServiceRoleClient,
    *,
    order_id: str,
    actor_id: str,
    actor_roles: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    response = (
        service.client.table("orders")
        .select("id, cod, vendor_id, cod_phone_confirmed_at, cod_phone_confirmed_by")
        .eq("id", order_id)
        .maybe_single()
        .execute()
    )
    row = response.data
    if not row:
        raise AppError(code="not_found", message="Order not found", http_status=404)
    if not bool(row.get("cod")):
        raise AppError(
            code="cod_phone_confirm_not_applicable",
            message="Phone confirmation applies only to cash-on-delivery orders",
            http_status=409,
        )
    if row.get("cod_phone_confirmed_at"):
        return {
            "order_id": order_id,
            "cod_phone_confirmed_at": row["cod_phone_confirmed_at"],
            "cod_phone_confirmed_by": row.get("cod_phone_confirmed_by"),
            "idempotent_replay": True,
        }

    refuse_own_shop_cash_call(
        service, vendor_id=row.get("vendor_id"), actor_id=actor_id, actor_roles=actor_roles
    )

    confirmed_at = datetime.now(UTC).isoformat()
    update = (
        service.client.table("orders")
        .update(
            {
                "cod_phone_confirmed_at": confirmed_at,
                "cod_phone_confirmed_by": actor_id,
            }
        )
        .eq("id", order_id)
        .execute()
    )
    updated = update.data
    if not updated:
        raise AppError(
            code="cod_phone_confirm_failed",
            message="Could not record COD phone confirmation",
            http_status=500,
        )
    first = updated[0] if isinstance(updated, list) else updated
    return {
        "order_id": order_id,
        "cod_phone_confirmed_at": first.get("cod_phone_confirmed_at", confirmed_at),
        "cod_phone_confirmed_by": first.get("cod_phone_confirmed_by", actor_id),
        "idempotent_replay": False,
    }


def refuse_own_shop_cash_call(
    service: ServiceRoleClient,
    *,
    vendor_id: object,
    actor_id: str,
    actor_roles: frozenset[str],
) -> None:
    """Only a superadmin may handle the cash call of an order from their own shop."""
    if "superadmin" not in actor_roles and _owns_shop(service, vendor_id, actor_id):
        raise AppError(
            code="cod_phone_confirm_own_shop",
            message="Another admin must handle a cash order from your own shop",
            http_status=403,
        )


def _owns_shop(service: ServiceRoleClient, vendor_id: object, actor_id: str) -> bool:
    if not vendor_id:
        return False
    response = (
        service.client.table("vendors")
        .select("owner_user_id")
        .eq("id", str(vendor_id))
        .maybe_single()
        .execute()
    )
    row = response.data if response is not None else None
    if not row:
        return False
    return str(row.get("owner_user_id")) == actor_id
