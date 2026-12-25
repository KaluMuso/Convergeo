"""Pre-dispatch COD phone confirmation (ops gate; no ledger)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Protocol

from app.errors import AppError
from app.services.branches.rules import normalize_zm_msisdn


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

    if "superadmin" not in actor_roles and _works_for_shop(service, row.get("vendor_id"), actor_id):
        raise AppError(
            code="cod_phone_confirm_own_shop",
            message="Another admin must confirm a cash order from your own shop",
            http_status=403,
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


def _one(service: ServiceRoleClient, table: str, columns: str, row_id: str) -> dict[str, Any]:
    response = service.client.table(table).select(columns).eq("id", row_id).maybe_single().execute()
    row = response.data if response is not None else None
    return dict(row) if row else {}


def _works_for_shop(service: ServiceRoleClient, vendor_id: object, actor_id: str) -> bool:
    """True for the shop's owner, its business's owner, and its managers and staff."""
    if not vendor_id:
        return False
    shop = _one(service, "vendors", "owner_user_id, business_id", str(vendor_id))
    if str(shop.get("owner_user_id")) == actor_id:
        return True
    business_id = shop.get("business_id")
    if not business_id:
        return False
    business = _one(service, "vendor_businesses", "owner_user_id", str(business_id))
    if str(business.get("owner_user_id")) == actor_id:
        return True
    response = (
        service.client.table("vendor_business_staff")
        .select("user_id, invite_msisdn, branch_ids, status")
        .eq("business_id", str(business_id))
        .execute()
    )
    # Invites are not linked to an account yet, so a seat is also matched by phone.
    actor = _one(service, "profiles", "phone", actor_id)
    phone = normalize_zm_msisdn(actor.get("phone"))
    for seat in response.data or []:
        branches = [str(branch) for branch in seat.get("branch_ids") or []]
        if seat.get("status") == "revoked" or (branches and str(vendor_id) not in branches):
            continue
        if str(seat.get("user_id")) == actor_id:
            return True
        if phone and normalize_zm_msisdn(seat.get("invite_msisdn")) == phone:
            return True
    return False
