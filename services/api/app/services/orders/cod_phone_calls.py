"""What happened on the confirmation call of a cash order: nobody answered, or a mistake.

"No answer" is kept in the audit log only. The order's own history is not used, because
the customer and the shop can read it.
"""

from __future__ import annotations

import json
from typing import Any, Protocol

from app.errors import AppError
from app.services.dispatch.state import ACTIVE_STATUSES
from app.services.orders.audit import run_sql_script, sql_literal
from app.services.orders.cod_phone_confirm import refuse_own_shop_cash_call
from app.services.orders.state import sql_uuid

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


def _confirmed_again() -> AppError:
    return AppError(
        code="cod_phone_confirmed_again",
        message="This order was confirmed again. Check it before you undo",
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


def _clear_confirmation(
    order_id: str,
    *,
    confirmed_at: str,
    actor_id: str,
    actor_roles: frozenset[str],
    request_id: str | None,
) -> dict[str, Any]:
    """Clear the confirmation made at ``confirmed_at``, and only that one.

    It stays when the order was sent, a courier is booked, or it was confirmed again. One
    transaction on the locked order. A booking takes the same lock, so whichever comes
    second sees what the first one saved. The audit line is part of it, so a confirmation is
    never cleared without one. Returns what was found, and whether it was cleared.
    """
    order_sql = sql_uuid(order_id, "order_id")
    open_sql = ",".join(sql_literal(status) for status in OPEN_STATUSES)
    active_sql = ",".join(sql_literal(status.value) for status in sorted(ACTIVE_STATUSES))
    confirmed_sql = f"{sql_literal(confirmed_at)}::timestamptz"
    actor_sql = sql_uuid(actor_id, "actor_id")
    roles_sql = ",".join(sql_literal(role) for role in sorted(actor_roles))
    request_sql = sql_literal(request_id) if request_id else "NULL"
    result = run_sql_script(f"""
BEGIN;
SELECT id FROM public.orders WHERE id = {order_sql} FOR UPDATE;
WITH seen AS (
  SELECT o.id, o.cod_phone_confirmed_at, o.cod_phone_confirmed_by,
    o.status IN ({open_sql}) AS still_open,
    o.cod_phone_confirmed_at IS NOT DISTINCT FROM {confirmed_sql} AS same_confirmation,
    EXISTS (
      SELECT 1 FROM public.dispatch_requests d
      WHERE d.order_id = o.id AND d.status IN ({active_sql})
    ) AS courier_booked
  FROM public.orders o WHERE o.id = {order_sql}
), cleared AS (
  UPDATE public.orders o
  SET cod_phone_confirmed_at = NULL, cod_phone_confirmed_by = NULL
  FROM seen
  WHERE o.id = seen.id AND seen.same_confirmation
    AND seen.still_open AND NOT seen.courier_booked
  RETURNING o.id
), audited AS (
  INSERT INTO public.audit_log
    (actor, action, entity_type, entity_id, before, after, actor_roles, request_id)
  SELECT {actor_sql}, {sql_literal(UNDO_ACTION)}, 'order', seen.id,
    jsonb_build_object(
      'cod_phone_confirmed_at', seen.cod_phone_confirmed_at,
      'cod_phone_confirmed_by', seen.cod_phone_confirmed_by
    ),
    jsonb_build_object('cod_phone_confirmed_at', NULL, 'undone', true),
    ARRAY[{roles_sql}]::text[], {request_sql}
  FROM seen JOIN cleared ON cleared.id = seen.id
)
SELECT json_build_object(
  'cod_phone_confirmed_at', cod_phone_confirmed_at,
  'cod_phone_confirmed_by', cod_phone_confirmed_by,
  'same_confirmation', same_confirmation,
  'still_open', still_open, 'courier_booked', courier_booked,
  'cleared', EXISTS (SELECT 1 FROM cleared)
)::text FROM seen;
COMMIT;
""")
    found = [row for row in result.rows if row.startswith("{")]
    if not result.ok or not found:
        raise RuntimeError(f"undo phone confirmation failed: {result.error}")
    return dict(json.loads(found[-1]))


def undo_cod_phone_confirm(
    service: ServiceRoleClient,
    *,
    order_id: str,
    actor_id: str,
    actor_roles: frozenset[str],
    request_id: str | None = None,
) -> dict[str, Any] | None:
    """Take a confirmation back. Returns what it was, or None when there was none.

    The audit line of a confirmation taken back is already saved when this returns.

    Only the confirmation read here is cleared, so a slow undo leaves a newer one alone.
    """
    order = _load_open_cash_order(service, order_id, actor_id=actor_id, actor_roles=actor_roles)
    confirmed_at = order.get("cod_phone_confirmed_at")
    if not confirmed_at:
        return None
    found = _clear_confirmation(
        order_id,
        confirmed_at=str(confirmed_at),
        actor_id=actor_id,
        actor_roles=actor_roles,
        request_id=request_id,
    )
    if not found["still_open"]:
        raise _too_late()
    if not found["cod_phone_confirmed_at"]:
        return None
    if not found["same_confirmation"]:
        raise _confirmed_again()
    if not found["cleared"]:
        raise _courier_booked()
    return {key: found[key] for key in ("cod_phone_confirmed_at", "cod_phone_confirmed_by")}
