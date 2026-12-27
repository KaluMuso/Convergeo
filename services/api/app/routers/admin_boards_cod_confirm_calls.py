"""Read-only admin board: cash delivery orders still waiting for the phone-confirmation call.

A shop cannot send a cash-on-delivery order until an admin has called the customer and
pressed "Confirmed by phone" (#2003). This is the list those admins work from. It shows
no phone number: the number is on the order page, for admins who may confirm it.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Protocol
from uuid import UUID

from app.deps import get_supabase_client
from app.routers.admin_base import router as admin_router
from app.services.orders.admin_lists import load_order_totals
from fastapi import APIRouter, Depends
from pydantic import BaseModel

boards_router = APIRouter(prefix="/boards", tags=["admin-boards"])

# Orders a shop could still ship. Delivered/shipped/cancelled orders need no call.
_OPEN_STATUSES = ("placed", "confirmed", "processing", "ready")
# One page. Fetch one extra row so the board can say plainly when more are waiting.
_PAGE_SIZE = 25


class ServiceRoleClient(Protocol):
    client: Any


class CodConfirmCallRow(BaseModel):
    order_id: UUID
    order_status: str
    total_ngwee: int
    vendor_display_name: str
    placed_at: datetime


class CodConfirmCallsBoardOut(BaseModel):
    items: list[CodConfirmCallRow]
    has_more: bool = False


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    text = str(value or "").replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return datetime.now(UTC)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


@boards_router.get("/cod-confirm-calls", response_model=CodConfirmCallsBoardOut)
def cod_confirm_calls_board(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> CodConfirmCallsBoardOut:
    """Cash delivery orders whose customer phone has not been confirmed yet, oldest first."""
    response = (
        service_client.client.table("orders")
        .select(
            "id, status, vendor_id, created_at, "
            "delivery_fee_ngwee, platform_fee_ngwee, coupon_discount_ngwee"
        )
        .eq("cod", True)
        .eq("fulfilment", "delivery")
        .is_("cod_phone_confirmed_at", "null")
        .in_("status", list(_OPEN_STATUSES))
        .order("created_at", desc=False)
        .limit(_PAGE_SIZE + 1)
        .execute()
    )
    all_rows = [row for row in (response.data or []) if isinstance(row, dict)]
    has_more = len(all_rows) > _PAGE_SIZE
    rows = all_rows[:_PAGE_SIZE]
    vendor_ids = sorted({str(row["vendor_id"]) for row in rows if row.get("vendor_id")})
    vendors: dict[str, str] = {}
    if vendor_ids:
        vendor_resp = (
            service_client.client.table("vendors")
            .select("id, display_name")
            .in_("id", vendor_ids)
            .execute()
        )
        for vendor_row in vendor_resp.data or []:
            if isinstance(vendor_row, dict):
                vendors[str(vendor_row["id"])] = str(vendor_row.get("display_name") or "")
    totals = load_order_totals(service_client.client, rows)
    items = [
        CodConfirmCallRow(
            order_id=row["id"],
            order_status=str(row.get("status") or ""),
            total_ngwee=totals[str(row["id"])],
            vendor_display_name=vendors.get(str(row.get("vendor_id") or ""), "—"),
            placed_at=_parse_timestamp(row.get("created_at")),
        )
        for row in rows
    ]
    return CodConfirmCallsBoardOut(items=items, has_more=has_more)


admin_router.include_router(boards_router)
