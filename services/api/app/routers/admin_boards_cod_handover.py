"""Read-only admin board: cash-on-delivery orders awaiting customer handover."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Protocol
from uuid import UUID

from app.deps import get_supabase_client
from app.routers.admin_base import router as admin_router
from app.services.dispatch.state import fetch_dispatch
from app.services.payments import door as door_payments
from fastapi import APIRouter, Depends
from pydantic import BaseModel

boards_router = APIRouter(prefix="/boards", tags=["admin-boards"])

_ACTIVE_DISPATCH = ("requested", "accepted", "picked_up")
# One page. Fetch one extra row so the board can say plainly when more are waiting
# (a silent cut-off could hide a rider who still owes cash).
_PAGE_SIZE = 25


class ServiceRoleClient(Protocol):
    client: Any


class CodHandoverRow(BaseModel):
    order_id: UUID
    dispatch_id: UUID
    dispatch_status: str
    cod_amount_ngwee: int
    order_status: str
    vendor_display_name: str
    requested_at: datetime


class CodHandoverBoardOut(BaseModel):
    items: list[CodHandoverRow]
    has_more: bool = False


def _collect_ngwee(dispatch_id: str) -> int:
    """Settlement-aware cash still to collect (0 when paid at door by mobile money)."""
    return door_payments.rider_cash_due_ngwee(fetch_dispatch(dispatch_id))


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    text = str(value or "").replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return datetime.now(UTC)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


@boards_router.get("/cod-handover", response_model=CodHandoverBoardOut)
def cod_handover_board(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> CodHandoverBoardOut:
    """COD delivery dispatches in flight — cash still to be collected at handover."""
    response = (
        service_client.client.table("dispatch_requests")
        .select(
            "id, order_id, status, cod_amount_ngwee, requested_at, "
            "orders!inner(id, status, vendor_id, cod)"
        )
        .gt("cod_amount_ngwee", 0)
        .in_("status", list(_ACTIVE_DISPATCH))
        .order("requested_at", desc=False)
        .limit(_PAGE_SIZE + 1)
        .execute()
    )
    all_rows = response.data if isinstance(response.data, list) else []
    has_more = len(all_rows) > _PAGE_SIZE
    rows = all_rows[:_PAGE_SIZE]
    vendor_ids: set[str] = set()
    parsed: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        order_raw = row.get("orders")
        if not isinstance(order_raw, dict) or not order_raw.get("cod"):
            continue
        vendor_id = order_raw.get("vendor_id")
        if vendor_id:
            vendor_ids.add(str(vendor_id))
        parsed.append({**row, "_order": order_raw})
    vendors: dict[str, str] = {}
    if vendor_ids:
        vendor_resp = (
            service_client.client.table("vendors")
            .select("id, display_name")
            .in_("id", sorted(vendor_ids))
            .execute()
        )
        for vendor_row in vendor_resp.data or []:
            if isinstance(vendor_row, dict):
                vendors[str(vendor_row["id"])] = str(vendor_row.get("display_name") or "")
    items: list[CodHandoverRow] = []
    for row in parsed:
        order = row["_order"]
        vendor_key = str(order.get("vendor_id") or "")
        dispatch_id = str(row["id"])
        items.append(
            CodHandoverRow(
                order_id=order["id"],
                dispatch_id=UUID(dispatch_id),
                dispatch_status=str(row.get("status") or ""),
                cod_amount_ngwee=_collect_ngwee(dispatch_id),
                order_status=str(order.get("status") or ""),
                vendor_display_name=vendors.get(vendor_key, "—"),
                requested_at=_parse_timestamp(row.get("requested_at")),
            )
        )
    return CodHandoverBoardOut(items=items, has_more=has_more)


admin_router.include_router(boards_router)
