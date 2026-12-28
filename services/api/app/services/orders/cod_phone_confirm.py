"""Pre-dispatch COD phone confirmation (ops gate; no ledger)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Protocol

from app.errors import AppError
from app.services.branches.rules import normalize_zm_msisdn
from app.services.identity import AuthLookupError, lookup_confirmed_phone_strict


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
    refuse_own_shop_cash_call(
        service, vendor_id=row.get("vendor_id"), actor_id=actor_id, actor_roles=actor_roles
    )

    if row.get("cod_phone_confirmed_at"):
        return {
            "order_id": order_id,
            "cod_phone_confirmed_at": row["cod_phone_confirmed_at"],
            "cod_phone_confirmed_by": row.get("cod_phone_confirmed_by"),
            "idempotent_replay": True,
        }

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
    if "superadmin" not in actor_roles and _works_for_shop(service, vendor_id, actor_id):
        raise AppError(
            code="cod_phone_confirm_own_shop",
            message="Another admin must handle a cash order from your own shop",
            http_status=403,
        )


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
    seats = [seat for seat in response.data or [] if _covers(seat, str(vendor_id))]
    if any(str(seat.get("user_id")) == actor_id for seat in seats):
        return True
    invited = {normalize_zm_msisdn(seat.get("invite_msisdn")) for seat in seats} - {None}
    return bool(invited) and _holds_invited_phone(service, actor_id, invited)


def _covers(seat: dict[str, Any], vendor_id: str) -> bool:
    branches = [str(branch) for branch in seat.get("branch_ids") or []]
    return seat.get("status") != "revoked" and (not branches or vendor_id in branches)


def _holds_invited_phone(
    service: ServiceRoleClient, actor_id: str, invited: set[str | None]
) -> bool:
    """Invites are not linked to accounts yet, so seats are also matched by phone.

    The profile phone can be empty or edited by an admin, so the SMS-confirmed auth
    phone decides. Without one we cannot rule the actor out, so this refuses.
    """
    profile = _one(service, "profiles", "phone", actor_id)
    if normalize_zm_msisdn(profile.get("phone")) in invited:
        return True
    try:
        confirmed = lookup_confirmed_phone_strict(service, user_id=actor_id)
    except AuthLookupError as exc:
        raise AppError(
            code="cod_phone_confirm_check_failed",
            message="Could not check your phone number. Try again shortly",
            http_status=503,
        ) from exc
    if confirmed is None:
        raise AppError(
            code="cod_phone_confirm_phone_needed",
            message="Confirm your phone number or ask a superadmin to confirm this order",
            http_status=403,
        )
    return normalize_zm_msisdn(confirmed) in invited
