"""What happened on the confirmation call of a cash order: nobody answered, or a mistake.

"No answer" is kept in the audit log only. The order's own history is not used, because
the customer and the shop can read it.
"""

from __future__ import annotations

from typing import Any, Protocol

from app.errors import AppError
from app.services.dispatch.state import ACTIVE_STATUSES
from app.services.orders.cod_phone_confirm import refuse_own_shop_cash_call

NO_ANSWER_ACTION = "admin.cod.phone_no_answer"
UNDO_ACTION = "admin.cod.undo_confirm_phone"

# The order has not been sent yet, so the call still decides something.
OPEN_STATUSES = ("placed", "confirmed", "processing", "ready")


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


def _load_open_cash_order(
    service: ServiceRoleClient,
    order_id: str,
    *,
    actor_id: str,
    actor_roles: frozenset[str],
) -> dict[str, Any]:
    response = (
        service.client.table("orders")
        .select("id, cod, status, vendor_id, cod_phone_confirmed_at, cod_phone_confirmed_by")
        .eq("id", order_id)
        .maybe_single()
        .execute()
    )
    row = response.data if response is not None else None
    if not isinstance(row, dict):
        raise AppError(code="not_found", message="Order not found", http_status=404)
    if not bool(row.get("cod")):
        raise AppError(
            code="cod_phone_confirm_not_applicable",
            message="Phone confirmation applies only to cash-on-delivery orders",
            http_status=409,
        )
    if row.get("status") not in OPEN_STATUSES:
        raise _too_late()
    refuse_own_shop_cash_call(
        service, vendor_id=row.get("vendor_id"), actor_id=actor_id, actor_roles=actor_roles
    )
    return row


def _courier_booked() -> AppError:
    return AppError(
        code="cod_phone_undo_courier_booked",
        message="A courier is booked for this order. Cancel the courier first",
        http_status=409,
    )


def _too_late() -> AppError:
    return AppError(
        code="cod_phone_call_too_late",
        message="The order was already sent or closed",
        http_status=409,
    )


def check_no_answer_can_be_recorded(
    service: ServiceRoleClient,
    *,
    order_id: str,
    actor_id: str,
    actor_roles: frozenset[str],
) -> None:
    order = _load_open_cash_order(service, order_id, actor_id=actor_id, actor_roles=actor_roles)
    if order.get("cod_phone_confirmed_at"):
        raise AppError(
            code="cod_phone_already_confirmed",
            message="This order is already confirmed by phone",
            http_status=409,
        )


def load_no_answer_calls(service: ServiceRoleClient, *, order_id: str) -> tuple[int, str | None]:
    """How many calls got no answer, and when the last one was."""
    response = (
        service.client.table("audit_log")
        .select("at")
        .eq("entity_type", "order")
        .eq("entity_id", order_id)
        .eq("action", NO_ANSWER_ACTION)
        .order("at", desc=True)
        .limit(100)
        .execute()
    )
    rows = [row for row in (response.data or []) if isinstance(row, dict)]
    return len(rows), str(rows[0]["at"]) if rows else None


def _has_active_dispatch(service: ServiceRoleClient, order_id: str) -> bool:
    response = (
        service.client.table("dispatch_requests")
        .select("id")
        .eq("order_id", order_id)
        .in_("status", sorted(ACTIVE_STATUSES))
        .limit(1)
        .execute()
    )
    return bool(response.data)


def undo_cod_phone_confirm(
    service: ServiceRoleClient,
    *,
    order_id: str,
    actor_id: str,
    actor_roles: frozenset[str],
) -> dict[str, Any] | None:
    """Take a confirmation back. Returns what it was, or None when there was none.

    The update repeats both conditions, so an order that is sent (or confirmed again) at the
    same moment is left as it is. A courier booked between the first check and the update is
    caught by a second look afterwards, and the confirmation is put back.
    """
    order = _load_open_cash_order(service, order_id, actor_id=actor_id, actor_roles=actor_roles)
    confirmed_at = order.get("cod_phone_confirmed_at")
    if not confirmed_at:
        return None
    if _has_active_dispatch(service, order_id):
        raise _courier_booked()
    before = {
        "cod_phone_confirmed_at": confirmed_at,
        "cod_phone_confirmed_by": order.get("cod_phone_confirmed_by"),
    }
    updated = (
        service.client.table("orders")
        .update({"cod_phone_confirmed_at": None, "cod_phone_confirmed_by": None})
        .eq("id", order_id)
        .eq("cod_phone_confirmed_at", confirmed_at)
        .in_("status", list(OPEN_STATUSES))
        .execute()
    )
    if not updated.data:
        raise _too_late()
    if _has_active_dispatch(service, order_id):
        (
            service.client.table("orders")
            .update(before)
            .eq("id", order_id)
            .is_("cod_phone_confirmed_at", "null")
            .execute()
        )
        raise _courier_booked()
    return before
