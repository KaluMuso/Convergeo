"""Vendor-scoped read-only data exports."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Protocol

from app.core.auth import CurrentUser, require_role
from app.core.ratelimit import bump_rate_counter, raise_rate_limited
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.vendor_orders import _load_vendor_for_owner
from app.services.db_chunk import POSTGREST_PAGE_SIZE
from app.services.vendor_exports.orders_payouts_csv import (
    MAX_EXPORT_ROWS,
    build_orders_payouts_csv,
    ensure_export_row_cap,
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
    service_client: _ServiceRoleClient,
    vendor_id: str,
) -> None:
    allowed, retry_after = bump_rate_counter(
        scope=EXPORT_RATE_SCOPE,
        key=vendor_id,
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


def _raise_single_table_row_cap(*, row_count: int, table: str) -> None:
    if row_count > MAX_EXPORT_ROWS:
        raise AppError(
            code="export.too_many_rows",
            message=f"Export exceeds the maximum of {MAX_EXPORT_ROWS} rows",
            http_status=400,
            details={
                "message_key": "vendor.payouts.exportOrdersPayouts.errors.tooManyRows",
                "max_rows": MAX_EXPORT_ROWS,
                "row_count": row_count,
                "table": table,
            },
        )


def _paginate_vendor_rows(
    service_client: _ServiceRoleClient,
    *,
    table: str,
    columns: str,
    vendor_id: str,
    start: datetime,
    end: datetime,
) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    offset = 0
    while True:
        response = (
            service_client.client.table(table)
            .select(columns)
            .eq("vendor_id", vendor_id)
            .gte("created_at", start.isoformat())
            .lt("created_at", end.isoformat())
            .order("created_at")
            .order("id")
            .range(offset, offset + POSTGREST_PAGE_SIZE - 1)
            .execute()
        )
        batch = [row for row in _rows(response) if _in_range(row, start=start, end=end)]
        collected.extend(batch)
        _raise_single_table_row_cap(row_count=len(collected), table=table)
        if len(_rows(response)) < POSTGREST_PAGE_SIZE:
            break
        offset += POSTGREST_PAGE_SIZE
    return collected


def _fetch_orders_in_range(
    service_client: _ServiceRoleClient,
    *,
    vendor_id: str,
    start: datetime,
    end: datetime,
) -> list[dict[str, Any]]:
    return _paginate_vendor_rows(
        service_client,
        table="orders",
        columns="id, status, fulfilment, delivery_fee_ngwee, created_at",
        vendor_id=vendor_id,
        start=start,
        end=end,
    )


def _fetch_order_items_for_chunk(
    service_client: _ServiceRoleClient,
    chunk: list[str],
) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    offset = 0
    while True:
        response = (
            service_client.client.table("order_items")
            .select("order_id, qty, unit_price_ngwee")
            .in_("order_id", chunk)
            .order("order_id")
            .order("id")
            .range(offset, offset + POSTGREST_PAGE_SIZE - 1)
            .execute()
        )
        batch = _rows(response)
        collected.extend(batch)
        if len(batch) < POSTGREST_PAGE_SIZE:
            break
        offset += POSTGREST_PAGE_SIZE
        if offset > MAX_EXPORT_ROWS:
            raise AppError(
                code="export.too_many_rows",
                message=f"Export exceeds the maximum of {MAX_EXPORT_ROWS} order item rows",
                http_status=400,
                details={
                    "message_key": "vendor.payouts.exportOrdersPayouts.errors.tooManyRows",
                    "max_rows": MAX_EXPORT_ROWS,
                    "table": "order_items",
                },
            )
    return collected


def _fetch_order_items(
    service_client: _ServiceRoleClient,
    order_ids: list[str],
) -> dict[str, list[dict[str, Any]]]:
    if not order_ids:
        return {}

    grouped: dict[str, list[dict[str, Any]]] = {}
    from app.services.db_chunk import chunk_ids

    total_items = 0
    for chunk in chunk_ids(order_ids):
        for row in _fetch_order_items_for_chunk(service_client, chunk):
            total_items += 1
            if total_items > MAX_EXPORT_ROWS:
                raise AppError(
                    code="export.too_many_rows",
                    message=f"Export exceeds the maximum of {MAX_EXPORT_ROWS} order item rows",
                    http_status=400,
                    details={
                        "message_key": "vendor.payouts.exportOrdersPayouts.errors.tooManyRows",
                        "max_rows": MAX_EXPORT_ROWS,
                        "row_count": total_items,
                        "table": "order_items",
                    },
                )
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
    return _paginate_vendor_rows(
        service_client,
        table="payouts",
        columns="id, amount_ngwee, rail, status, lenco_reference, created_at",
        vendor_id=vendor_id,
        start=start,
        end=end,
    )


@router.get("/orders-payouts")
def export_orders_payouts_csv(
    _request: Request,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
    from_day: Annotated[date, Query(alias="from", description="First day (inclusive), Lusaka.")],
    to_day: Annotated[date, Query(alias="to", description="Last day (inclusive), Lusaka.")],
) -> Response:
    validate_export_date_range(from_day=from_day, to_day=to_day)
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    vendor_id = str(vendor["id"])
    _bump_export_limit(service_client=service_client, vendor_id=vendor_id)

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
    ensure_export_row_cap(order_count=len(orders), payout_count=len(payouts))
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
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
        },
    )