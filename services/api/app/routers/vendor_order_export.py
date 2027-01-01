"""Vendor order export: ``GET /vendor/orders/export.csv`` (#1333).

Orders and their lines only. Payout, fee and customer contact data are not in this file.
The shop is the signed-in vendor's own; there is no way to ask for another shop's orders.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Final, Literal

from app.core.auth import CurrentUser, require_role
from app.core.ratelimit import bump_rate_counter, raise_rate_limited
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.vendor_order_queue import (
    LUSAKA_TZ,
    _rows,
    _ServiceRoleClient,
)
from app.routers.vendor_orders import _load_vendor_for_owner
from app.services.order_item_titles import display_title, resolve_missing_titles
from app.services.orders.export_csv import build_rows, render_csv
from fastapi import APIRouter, Depends, Query, Request, Response

logger = logging.getLogger(__name__)

# Text of the database error for a scope missing from the manifest
# (public.bump_rate_counter, P0001).
UNREGISTERED_SCOPE_MESSAGE: Final = "invalid rate counter scope"
router = APIRouter(prefix="/vendor/orders", tags=["vendor-orders"])

MAX_RANGE_DAYS: Final = 366
DEFAULT_RANGE_DAYS: Final = 30
MAX_ORDERS: Final = 5000
PAGE_SIZE: Final = 1000
EXPORT_LIMIT_PER_MINUTE: Final = 6

ExportStatus = Literal[
    "placed",
    "confirmed",
    "processing",
    "ready",
    "shipped",
    "delivered",
    "completed",
    "cancelled",
]


def _bad_request(message: str, key: str) -> AppError:
    return AppError(
        code="validation_error",
        message=message,
        http_status=400,
        details={"message_key": key},
    )


def resolve_window(
    *, start: date | None, end: date | None, today: date
) -> tuple[date, date, datetime, datetime]:
    """Inclusive Lusaka dates -> (start, end, UTC start inclusive, UTC end exclusive)."""
    last = end or today
    first = start or (last - timedelta(days=DEFAULT_RANGE_DAYS))
    if first > last:
        raise _bad_request("The start date is after the end date", "vendor.orders.export.badRange")
    if (last - first).days >= MAX_RANGE_DAYS:
        raise _bad_request(
            f"Choose at most {MAX_RANGE_DAYS} days at a time", "vendor.orders.export.rangeTooLong"
        )
    lo = datetime.combine(first, datetime.min.time(), tzinfo=LUSAKA_TZ).astimezone(UTC)
    hi = datetime.combine(
        last + timedelta(days=1), datetime.min.time(), tzinfo=LUSAKA_TZ
    ).astimezone(UTC)
    return first, last, lo, hi


def _load_orders_in_window(
    service_client: _ServiceRoleClient,
    vendor_id: str,
    *,
    lo: datetime,
    hi: datetime,
    status: str | None,
) -> list[dict[str, Any]]:
    orders: list[dict[str, Any]] = []
    offset = 0
    while True:
        query = (
            service_client.client.table("orders")
            .select(
                "id, status, fulfilment, delivery_fee_ngwee, coupon_discount_ngwee, "
                "created_at, cod, order_lane"
            )
            .eq("vendor_id", vendor_id)
            .gte("created_at", lo.isoformat())
            .lt("created_at", hi.isoformat())
        )
        if status is not None:
            query = query.eq("status", status)
        page = _rows(
            query.order("created_at", desc=False)
            .order("id", desc=False)
            .range(offset, offset + PAGE_SIZE - 1)
            .execute()
        )
        orders.extend(page)
        if len(orders) > MAX_ORDERS:
            raise _bad_request(
                f"More than {MAX_ORDERS} orders in this range. Choose fewer days",
                "vendor.orders.export.tooManyOrders",
            )
        if len(page) < PAGE_SIZE:
            return orders
        offset += PAGE_SIZE


ITEM_ORDER_CHUNK = 50


def _load_items(
    service_client: _ServiceRoleClient, order_ids: list[str]
) -> dict[str, list[dict[str, Any]]]:
    """Every line of every order. Paged, because one response holds at most 1000 rows and a
    cut-off answer would silently drop order lines from an accounts file."""
    grouped: dict[str, list[dict[str, Any]]] = {order_id: [] for order_id in order_ids}
    rows: list[dict[str, Any]] = []
    for start in range(0, len(order_ids), ITEM_ORDER_CHUNK):
        chunk = order_ids[start : start + ITEM_ORDER_CHUNK]
        offset = 0
        while True:
            page = _rows(
                service_client.client.table("order_items")
                .select(
                    "id, order_id, qty, unit_price_ngwee, title_snapshot, created_at, item_kind"
                )
                .in_("order_id", chunk)
                .order("id", desc=False)
                .range(offset, offset + PAGE_SIZE - 1)
                .execute()
            )
            rows.extend(page)
            if len(page) < PAGE_SIZE:
                break
            offset += PAGE_SIZE
    resolved = resolve_missing_titles(service_client.client, rows)
    for row in rows:
        row["title_snapshot"] = display_title(row, resolved)
        grouped.setdefault(str(row["order_id"]), []).append(row)
    return grouped


def _product_orders_only(
    orders: list[dict[str, Any]], items: dict[str, list[dict[str, Any]]]
) -> list[dict[str, Any]]:
    """Ticket and service orders are not in this file: their lines would not add up to what
    the shopper paid (ticket fee, deposits), so they stay out of an accounts export."""

    def is_product(order: dict[str, Any]) -> bool:
        if order.get("order_lane", "goods") != "goods":
            return False
        lines = items.get(str(order["id"]), [])
        return all(line.get("item_kind", "product") == "product" for line in lines)

    return [order for order in orders if is_product(order)]


@router.get("/export.csv")
def export_vendor_orders_csv(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    status: Annotated[ExportStatus | None, Query()] = None,
) -> Response:
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    vendor_id = str(vendor["id"])
    try:
        allowed, retry_after = bump_rate_counter(
            scope="vendor_orders_export",
            key=vendor_id,
            window=timedelta(seconds=60),
            limit=EXPORT_LIMIT_PER_MINUTE,
            client=service_client.client,
        )
    except Exception as exc:
        # Only the one expected case lets the download through: the database
        # rejecting this scope because its migration has not been pushed yet.
        # A limiter that is down, or any other error, is NOT waved through.
        if UNREGISTERED_SCOPE_MESSAGE not in str(exc).lower():
            raise
        logger.warning("vendor_orders_export_rate_scope_not_registered")
        allowed, retry_after = True, 0
    if not allowed:
        raise_rate_limited(
            retry_after=retry_after,
            message_key="vendor.orders.export.rateLimited",
            message="Too many exports. Wait a minute and try again",
        )
    today = datetime.now(tz=UTC).astimezone(LUSAKA_TZ).date()
    first, last, lo, hi = resolve_window(start=date_from, end=date_to, today=today)
    orders = _load_orders_in_window(service_client, vendor_id, lo=lo, hi=hi, status=status)
    items = _load_items(service_client, [str(o["id"]) for o in orders])
    orders = _product_orders_only(orders, items)
    for order in orders:
        if not items.get(str(order["id"])):
            logger.warning("order_export_order_without_lines", extra={"order_id": order["id"]})
    body = render_csv(build_rows(orders, items))
    filename = f"orders-{first.isoformat()}-to-{last.isoformat()}.csv"
    return Response(
        content=body.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
