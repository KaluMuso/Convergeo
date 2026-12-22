"""Read-only admin board: today's orders grouped by status (Africa/Lusaka day)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Protocol
from uuid import UUID

from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router as admin_router
from app.routers.admin_dashboards import OrdersByStatusOut
from app.services.orders.audit import run_sql_script
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

boards_router = APIRouter(prefix="/boards", tags=["admin-boards"])

_ORDER_STATUSES = (
    "placed",
    "confirmed",
    "processing",
    "ready",
    "shipped",
    "delivered",
    "completed",
    "cancelled",
)


class ServiceRoleClient(Protocol):
    client: Any


class OrderTodayRow(BaseModel):
    id: UUID
    status: str
    total_ngwee: int = 0
    vendor_display_name: str = ""
    created_at: datetime


class OrdersTodayBoardOut(BaseModel):
    """Lusaka calendar day boundary in UTC; counts and a newest-first sample."""

    day: str = Field(description="Africa/Lusaka calendar date (YYYY-MM-DD)")
    by_status: OrdersByStatusOut
    orders: list[OrderTodayRow] = Field(default_factory=list)


def _lusaka_day_bounds() -> tuple[str, datetime, datetime]:
    """Return (YYYY-MM-DD in Lusaka, start_utc inclusive, end_utc exclusive)."""
    # Zambia uses CAT (UTC+2) year-round.
    now_utc = datetime.now(UTC)
    lusaka_now = now_utc + timedelta(hours=2)
    day = lusaka_now.date().isoformat()
    day_start = datetime(lusaka_now.year, lusaka_now.month, lusaka_now.day, tzinfo=UTC)
    start_lusaka = day_start - timedelta(hours=2)
    end_lusaka = start_lusaka + timedelta(days=1)
    return day, start_lusaka, end_lusaka


def _orders_today_by_status() -> OrdersByStatusOut:
    filters = ",\n  ".join(
        f"count(*) FILTER (WHERE o.status = '{status}')" for status in _ORDER_STATUSES
    )
    script = f"""
WITH bounds AS (
  SELECT
    (date_trunc('day', now() AT TIME ZONE 'Africa/Lusaka')
      AT TIME ZONE 'Africa/Lusaka') AS start_utc,
    ((date_trunc('day', now() AT TIME ZONE 'Africa/Lusaka') + interval '1 day')
      AT TIME ZONE 'Africa/Lusaka') AS end_utc
)
SELECT concat_ws('|',
  {filters}
)
FROM public.orders o
CROSS JOIN bounds b
WHERE o.created_at >= b.start_utc AND o.created_at < b.end_utc;
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        raise AppError(
            code="board_query_failed",
            message="Failed to load today's order counts",
            http_status=500,
            details={"error": result.error},
        )
    counts = [int(part) for part in result.rows[0].split("|")]
    return OrdersByStatusOut(**dict(zip(_ORDER_STATUSES, counts, strict=True)))


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    text = str(value or "").replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return datetime.now(UTC)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


# PostgREST caps a response at max_rows (1000 in supabase/config.toml), so page the items.
_ITEMS_PAGE_SIZE = 1000


def _load_items_totals(service_client: ServiceRoleClient, order_ids: set[str]) -> dict[str, int]:
    """Sum qty * unit price per order, paging past the PostgREST row cap."""
    totals: dict[str, int] = {}
    if not order_ids:
        return totals
    ids = sorted(order_ids)
    start = 0
    while True:
        response = (
            service_client.client.table("order_items")
            .select("order_id, qty, unit_price_ngwee")
            .in_("order_id", ids)
            .order("id")
            .range(start, start + _ITEMS_PAGE_SIZE - 1)
            .execute()
        )
        page = response.data if isinstance(response.data, list) else []
        for item in page:
            qty, unit = item.get("qty"), item.get("unit_price_ngwee")
            if isinstance(qty, int) and isinstance(unit, int):
                key = str(item.get("order_id"))
                totals[key] = totals.get(key, 0) + qty * unit
        if len(page) < _ITEMS_PAGE_SIZE:
            return totals
        start += _ITEMS_PAGE_SIZE


@boards_router.get("/orders-today", response_model=OrdersTodayBoardOut)
def orders_today_board(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> OrdersTodayBoardOut:
    day, start_utc, end_utc = _lusaka_day_bounds()
    by_status = _orders_today_by_status()
    response = (
        service_client.client.table("orders")
        .select(
            "id, status, created_at, vendor_id, delivery_fee_ngwee, "
            "coupon_discount_ngwee, platform_fee_ngwee"
        )
        .gte("created_at", start_utc.isoformat())
        .lt("created_at", end_utc.isoformat())
        .order("created_at", desc=True)
        .limit(50)
        .execute()
    )
    rows = response.data if isinstance(response.data, list) else []
    order_ids = {str(row["id"]) for row in rows if isinstance(row, dict) and row.get("id")}
    items_totals = _load_items_totals(service_client, order_ids)
    vendor_ids = {
        str(row["vendor_id"]) for row in rows if isinstance(row, dict) and row.get("vendor_id")
    }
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
    orders: list[OrderTodayRow] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        vendor_key = str(row.get("vendor_id") or "")
        order_key = str(row["id"])
        delivery_fee = max(0, int(row.get("delivery_fee_ngwee") or 0))
        coupon_discount = max(0, int(row.get("coupon_discount_ngwee") or 0))
        platform_fee = max(0, int(row.get("platform_fee_ngwee") or 0))
        # Same as the amount charged at checkout: items + delivery - coupon + buyer-paid fee.
        total_ngwee = items_totals.get(order_key, 0) + delivery_fee - coupon_discount + platform_fee
        orders.append(
            OrderTodayRow(
                id=row["id"],
                status=str(row.get("status") or ""),
                total_ngwee=max(0, total_ngwee),
                vendor_display_name=vendors.get(vendor_key, "—"),
                created_at=_parse_timestamp(row.get("created_at")),
            )
        )
    return OrdersTodayBoardOut(day=day, by_status=by_status, orders=orders)


admin_router.include_router(boards_router)
