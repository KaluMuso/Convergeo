"""Vendor-scoped read-only data exports."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Protocol

from app.core.auth import CurrentUser, require_role
from app.core.ratelimit import bump_rate_counter, raise_rate_limited
from app.deps import get_supabase_client
from app.routers.vendor_orders import _load_vendor_for_owner
from app.services.vendor_exports.orders_payouts_csv import (
    build_orders_payouts_csv,
    export_filename,
    lusaka_day_range_bounds,
    validate_export_date_range,
)
from fastapi import APIRouter, Depends, Query, Request, Response

router = APIRouter(prefix="/vendor/export", tags=["vendor-export"])

EXPORT_LIMIT_PER_MINUTE = 30
EXPORT_RATE_SCOPE = "vendor_export_orders_payouts"


class _ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


def _in_range(row: dict[str, Any], *, start: datetime, end: datetime) -> bool:
    raw = str(row.get("created_at") or "")
    if not raw:
        return False
    normalized = raw.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return False
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    instant = parsed.astimezone(UTC)
    return start <= instant < end


def _bump_export_limit(
    *,
    request: Request,
    service_client: _ServiceRoleClient,
    vendor_id: str,
) -> None:
    allowed, retry_after = bump_rate_counter(
        scope=EXPORT_RATE_SCOPE,
        key=f"{vendor_id}:{request.client.host if request.client else 'unknown'}",
        window=timedelta(seconds=60),
        limit=EXPORT_LIMIT_PER_MINUTE,
        client=service_client.client,
    )
    if not allowed:
        raise_rate_limited(
            retry_after=retry_after,
            message_key="vendor.payouts.exportOrdersPayouts.errors.rateLimited",
            message="Too many export requests",
        )


def _fetch_orders_in_range(
    service_client: _ServiceRoleClient,
    *,
    vendor_id: str,
    start: datetime,
    end: datetime,
) -> list[dict[str, Any]]:
    response = (
        service_client.client.table("orders")
        .select("id, status, fulfilment, delivery_fee_ngwee, created_at")
        .eq("vendor_id", vendor_id)
        .gte("created_at", start.isoformat())
        .lt("created_at", end.isoformat())
        .order("created_at")
        .execute()
    )
    return [row for row in _rows(response) if _in_range(row, start=start, end=end)]


def _fetch_order_items(
    service_client: _ServiceRoleClient,
    order_ids: list[str],
) -> dict[str, list[dict[str, Any]]]:
    if not order_ids:
        return {}
    response = (
        service_client.client.table("order_items")
        .select("order_id, qty, unit_price_ngwee")
        .in_("order_id", order_ids)
        .execute()
    )
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in _rows(response):
        order_id = str(row["order_id"])
        grouped.setdefault(order_id, []).append(row)
    return grouped


def _fetch_payouts_in_range(
    service_client: _ServiceRoleClient,
    *,
    vendor_id: str,
    start: datetime,
    end: datetime,
) -> list[dict[str, Any]]:
    response = (
        service_client.client.table("payouts")
        .select("id, amount_ngwee, rail, status, lenco_reference, created_at")
        .eq("vendor_id", vendor_id)
        .gte("created_at", start.isoformat())
        .lt("created_at", end.isoformat())
        .order("created_at")
        .execute()
    )
    return [row for row in _rows(response) if _in_range(row, start=start, end=end)]


@router.get("/orders-payouts")
def export_orders_payouts_csv(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
    from_day: Annotated[date, Query(alias="from", description="First day (inclusive), Lusaka.")],
    to_day: Annotated[date, Query(alias="to", description="Last day (inclusive), Lusaka.")],
) -> Response:
    validate_export_date_range(from_day=from_day, to_day=to_day)
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    vendor_id = str(vendor["id"])
    _bump_export_limit(request=request, service_client=service_client, vendor_id=vendor_id)

    start, end = lusaka_day_range_bounds(from_day=from_day, to_day=to_day)
    orders = _fetch_orders_in_range(
        service_client,
        vendor_id=vendor_id,
        start=start,
        end=end,
    )
    payouts = _fetch_payouts_in_range(
        service_client,
        vendor_id=vendor_id,
        start=start,
        end=end,
    )
    order_items = _fetch_order_items(
        service_client,
        [str(row["id"]) for row in orders],
    )
    csv_body = build_orders_payouts_csv(
        orders=orders,
        order_items_by_order=order_items,
        payouts=payouts,
    )
    filename = export_filename(from_day=from_day, to_day=to_day)
    return Response(
        content=csv_body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )