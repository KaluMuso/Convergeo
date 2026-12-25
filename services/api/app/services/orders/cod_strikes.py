"""Cash refusal / no-show strikes (#1810). The DB functions are the only writers."""

from __future__ import annotations

from typing import Any, Literal

from app.errors import AppError
from app.services.orders.audit import run_sql_script, sql_literal
from app.services.orders.state import sql_uuid

StrikeKind = Literal["refusal", "no_show"]

_MARKER_ERRORS: tuple[tuple[str, str, int, str], ...] = (
    (
        "FIXA_COD_STRIKE_KIND",
        "cod_strike_kind_invalid",
        422,
        "Only a refusal or a no-show counts as a strike",
    ),
    ("FIXA_COD_STRIKE_NOTE", "cod_strike_note_required", 422, "A note is required"),
    (
        "FIXA_COD_STRIKE_REASON",
        "cod_strike_reason_required",
        422,
        "A reason is required to reset a strike",
    ),
    ("FIXA_COD_STRIKE_ORDER", "cod_strike_order_invalid", 409, "Strikes apply to cash orders only"),
    (
        "FIXA_COD_STRIKE_NOT_FAILED",
        "cod_strike_order_not_failed",
        409,
        "Cancel the order or record the failed delivery before counting a strike",
    ),
    ("FIXA_COD_STRIKE_MISSING", "not_found", 404, "Strike not found"),
    (
        "FIXA_COD_STRIKE_ALREADY_RESET",
        "cod_strike_already_reset",
        409,
        "This strike was already reset",
    ),
)


def _map_error(error: str) -> AppError:
    for marker, code, status, message in _MARKER_ERRORS:
        if marker in error:
            return AppError(code=code, message=message, http_status=status)
    return AppError(
        code="cod_strike_failed",
        message="Could not update the cash strike",
        http_status=500,
    )


def record_cod_strike(*, order_id: str, kind: StrikeKind, note: str, actor_id: str) -> str:
    """Record one strike for an order (replay returns the existing strike id)."""
    result = run_sql_script(
        "SELECT public.record_cod_strike("
        f"{sql_uuid(order_id, 'order_id')}, {sql_literal(kind)}, {sql_literal(note)}, "
        f"{sql_uuid(actor_id, 'actor_id')});"
    )
    if not result.ok or not result.rows:
        raise _map_error(result.error or "")
    return str(result.rows[0]).strip()


def reset_cod_strike(*, strike_id: str, reason: str, actor_id: str) -> None:
    result = run_sql_script(
        "SELECT public.reset_cod_strike("
        f"{sql_uuid(strike_id, 'strike_id')}, {sql_uuid(actor_id, 'actor_id')}, "
        f"{sql_literal(reason)});"
    )
    if not result.ok:
        raise _map_error(result.error or "")


_LIST_COLUMNS = (
    "id, order_id, customer_id, kind, note, created_by, created_at, "
    "reset_at, reset_by, reset_reason"
)


def list_cod_strikes(
    client: Any, *, active_only: bool, order_id: str | None, limit: int, offset: int
) -> list[dict[str, Any]]:
    """Newest first. The phone codes are never returned."""
    query = client.table("cod_strikes").select(_LIST_COLUMNS)
    if active_only:
        query = query.is_("reset_at", "null")
    if order_id is not None:
        query = query.eq("order_id", order_id)
    response = (
        query.order("created_at", desc=True).order("id").range(offset, offset + limit - 1).execute()
    )
    data = getattr(response, "data", None)
    if not isinstance(data, list):
        raise AppError(
            code="cod_strike_failed", message="Could not read the cash strikes", http_status=503
        )
    return [row for row in data if isinstance(row, dict)]
