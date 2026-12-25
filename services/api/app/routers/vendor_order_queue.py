"""Vendor order queue + daily-driver dashboard (M12-P07)."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal, Protocol
from zoneinfo import ZoneInfo

from app.core.auth import CurrentUser, require_role
from app.deps import get_supabase_client
from app.routers.vendor_orders import (
    VendorActionName,
    _available_vendor_actions,
    _load_vendor_for_owner,
    courier_dispatch_owns_shipping,
)
from app.schemas.base import StrictModel
from app.services.order_item_titles import display_title, resolve_missing_titles
from app.services.orders.service_orders import COMMISSION_BASIS_SELECT, without_service_orders
from fastapi import APIRouter, Depends, Query

router = APIRouter(prefix="/vendor/orders", tags=["vendor-orders"])

LUSAKA_TZ = ZoneInfo("Africa/Lusaka")
CONFIRM_SLA_HOURS = 2

QueueStatusFilter = Literal[
    "all",
    "needs_action",
    "placed",
    "confirmed",
    "processing",
    "ready",
    "shipped",
    "delivered",
    "completed",
    "cancelled",
]

NEEDS_ACTION_STATUSES = frozenset({"placed", "confirmed", "processing"})


class _ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


class OrderQueueItem(StrictModel):
    id: str
    status: str
    fulfilment: str
    total_ngwee: int
    item_count: int
    preview_title: str
    created_at: str
    available_actions: list[VendorActionName]
    urgency: int


class VendorDashboardResponse(StrictModel):
    takings_ngwee: int
    takings_date: str
    needs_action: list[OrderQueueItem]
    queue_counts: dict[str, int]
    # Merchandise category retained for existing clients and legacy sellers.
    archetype: str | None = None
    # Strategy operating archetype; drives tailored workbench guidance.
    business_archetype: str | None = None


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)]


def lusaka_day_bounds(
    *,
    now: datetime | None = None,
) -> tuple[datetime, datetime]:
    """Return UTC instants for the start (inclusive) and end (exclusive) of today in Lusaka."""
    instant = now or datetime.now(tz=UTC)
    lusaka_now = instant.astimezone(LUSAKA_TZ)
    lusaka_start = lusaka_now.replace(hour=0, minute=0, second=0, microsecond=0)
    lusaka_end = lusaka_start + timedelta(days=1)
    return lusaka_start.astimezone(UTC), lusaka_end.astimezone(UTC)


def _parse_timestamp(value: str) -> datetime:
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _order_items_subtotal(items: list[dict[str, Any]]) -> int:
    total = 0
    for row in items:
        total += int(row["qty"]) * int(row["unit_price_ngwee"])
    return total


def _order_total_ngwee(*, items: list[dict[str, Any]], delivery_fee_ngwee: int) -> int:
    return _order_items_subtotal(items) + int(delivery_fee_ngwee)


def _preview_title(items: list[dict[str, Any]]) -> str:
    if not items:
        return "Order"
    title = items[0].get("title_snapshot")
    if isinstance(title, str) and title.strip():
        return title.strip()
    return "Order"


def _needs_action_for_order(
    *,
    status: str,
    fulfilment: str,
    paid: bool = True,
    cod: bool = False,
) -> bool:
    actions = _available_vendor_actions(
        status=status,
        fulfilment=fulfilment,
        paid=paid,
        cod=cod,
    )
    return bool(actions)


# A finished order never belongs under "Do this now", even if a caller still
# attaches a pack action. Cancelled orders are already off the queue list.
_HOME_FINISHED_STATUSES = frozenset({"completed", "cancelled"})


def _queue_item_needs_action(item: OrderQueueItem) -> bool:
    """Prefer persisted available_actions (already payment-gated) over recompute."""
    if item.status in _HOME_FINISHED_STATUSES:
        return False
    return bool(item.available_actions)


def compute_urgency(*, status: str, created_at: datetime, now: datetime) -> int:
    """Lower urgency value sorts earlier. Placed orders breach SLA first."""
    age_seconds = max(0, int((now - created_at).total_seconds()))
    if status == "placed":
        sla_seconds = CONFIRM_SLA_HOURS * 3600
        if age_seconds >= sla_seconds:
            return 0
        return 100 + age_seconds
    if status == "confirmed":
        return 1_000 + age_seconds
    if status == "processing":
        return 2_000 + age_seconds
    return 9_000 + age_seconds


def sort_needs_action(orders: list[OrderQueueItem]) -> list[OrderQueueItem]:
    return sorted(orders, key=lambda row: (row.urgency, row.created_at))


def compute_takings_ngwee(
    *,
    confirmed_events: list[dict[str, Any]],
    order_totals: dict[str, int],
    day_start_utc: datetime,
    day_end_utc: datetime,
) -> int:
    """Sum order totals confirmed within today's Lusaka window (inclusive start, exclusive end)."""
    total = 0
    seen: set[str] = set()
    for event in confirmed_events:
        order_id = str(event["order_id"])
        if order_id in seen:
            continue
        created_at = _parse_timestamp(str(event["created_at"]))
        if day_start_utc <= created_at < day_end_utc:
            total += order_totals.get(order_id, 0)
            seen.add(order_id)
    return total


def _event_counts_as_takings(
    event: dict[str, Any],
    order_row: dict[str, Any] | None,
) -> bool:
    """Is this status event the moment the order's money counts as collected?"""
    if order_row is None or str(order_row.get("status")) == "cancelled":
        return False
    to_status = str(event.get("to_status"))
    if bool(order_row.get("cod")):
        return to_status == "delivered"
    # A prepaid order can only be confirmed once its payment succeeded (PAY-01 in the
    # order state machine), so the confirmation itself is the paid moment. Looking the
    # payment up here would drop orders that already moved on to shipped/completed.
    return to_status == "confirmed"


def _load_vendor_orders(service_client: _ServiceRoleClient, vendor_id: str) -> list[dict[str, Any]]:
    response = (
        service_client.client.table("orders")
        .select(
            "id, status, fulfilment, delivery_fee_ngwee, created_at, cod, checkout_group_id, "
            + COMMISSION_BASIS_SELECT
        )
        .eq("vendor_id", vendor_id)
        .order("created_at", desc=True)
        .execute()
    )
    # Booked services are worked from the Jobs page and have no parcel steps.
    return without_service_orders(_rows(response))


# PostgREST carries `in.(...)` lists in the URL; a vendor with hundreds of orders produced
# query strings tens of KB long, past common proxy limits. Keep each request small and
# fetch the chunks concurrently.
IN_CHUNK_SIZE = 100
IN_CHUNK_WORKERS = 4


def _fetch_in_chunks(
    ids: list[str],
    fetch: Callable[[list[str]], list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    chunks = [ids[i : i + IN_CHUNK_SIZE] for i in range(0, len(ids), IN_CHUNK_SIZE)]
    if not chunks:
        return []
    if len(chunks) == 1:
        return fetch(chunks[0])
    with ThreadPoolExecutor(max_workers=min(IN_CHUNK_WORKERS, len(chunks))) as pool:
        return [row for rows in pool.map(fetch, chunks) for row in rows]


def _paid_checkout_group_ids(
    service_client: _ServiceRoleClient,
    checkout_group_ids: list[str],
) -> set[str]:
    unique_ids = sorted(set(checkout_group_ids))
    if not unique_ids:
        return set()

    def fetch(chunk: list[str]) -> list[dict[str, Any]]:
        response = (
            service_client.client.table("payments")
            .select("checkout_group_id")
            .in_("checkout_group_id", chunk)
            .eq("status", "success")
            .execute()
        )
        return _rows(response)

    return {str(row["checkout_group_id"]) for row in _fetch_in_chunks(unique_ids, fetch)}


def _load_items_by_order(
    service_client: _ServiceRoleClient,
    order_ids: list[str],
) -> dict[str, list[dict[str, Any]]]:
    if not order_ids:
        return {}

    def fetch(chunk: list[str]) -> list[dict[str, Any]]:
        response = (
            service_client.client.table("order_items")
            .select("id, order_id, item_kind, qty, unit_price_ngwee, title_snapshot, created_at")
            .in_("order_id", chunk)
            .execute()
        )
        return _rows(response)

    grouped: dict[str, list[dict[str, Any]]] = {order_id: [] for order_id in order_ids}
    rows = _fetch_in_chunks(order_ids, fetch)
    resolved = resolve_missing_titles(service_client.client, rows)
    for row in rows:
        row["title_snapshot"] = display_title(row, resolved)
        grouped.setdefault(str(row["order_id"]), []).append(row)
    return grouped


def _load_confirm_events(
    service_client: _ServiceRoleClient,
    order_ids: list[str],
    *,
    window: tuple[datetime, datetime] | None = None,
    to_statuses: tuple[str, ...] = ("confirmed",),
) -> list[dict[str, Any]]:
    """Status events (default: confirmations) for the given orders, optionally inside [start, end).

    The dashboard only needs today's confirmations, so it passes the Lusaka day window;
    without it every confirm event the vendor ever had is read (and silently truncated
    at the PostgREST row cap for busy vendors).
    """
    if not order_ids:
        return []

    def fetch(chunk: list[str]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for to_status in to_statuses:
            query = (
                service_client.client.table("order_events")
                .select("order_id, created_at, to_status")
                .in_("order_id", chunk)
                .eq("to_status", to_status)
            )
            if window is not None:
                query = query.gte("created_at", window[0].isoformat()).lt(
                    "created_at", window[1].isoformat()
                )
            rows.extend(_rows(query.order("created_at", desc=False).execute()))
        return rows

    return sorted(_fetch_in_chunks(order_ids, fetch), key=lambda row: str(row["created_at"]))


def _build_queue_item(
    *,
    order_row: dict[str, Any],
    items: list[dict[str, Any]],
    now: datetime,
    paid_checkout_ids: set[str] | None = None,
    courier_dispatch: bool = False,
) -> OrderQueueItem:
    order_id = str(order_row["id"])
    status = str(order_row["status"])
    fulfilment = str(order_row["fulfilment"])
    cod = bool(order_row.get("cod"))
    checkout_group_id = str(order_row.get("checkout_group_id") or "")
    paid = cod or (checkout_group_id in (paid_checkout_ids or set()))
    return OrderQueueItem(
        id=order_id,
        status=status,
        fulfilment=fulfilment,
        total_ngwee=_order_total_ngwee(
            items=items,
            delivery_fee_ngwee=int(order_row.get("delivery_fee_ngwee") or 0),
        ),
        item_count=len(items),
        preview_title=_preview_title(items),
        created_at=str(order_row["created_at"]),
        available_actions=_available_vendor_actions(
            status=status,
            fulfilment=fulfilment,
            paid=paid,
            cod=cod,
            courier_dispatch=courier_dispatch and fulfilment == "delivery",
        ),
        urgency=compute_urgency(
            status=status,
            created_at=_parse_timestamp(str(order_row["created_at"])),
            now=now,
        ),
    )


def _queue_counts(orders: list[OrderQueueItem]) -> dict[str, int]:
    counts = {
        "all": len(orders),
        "needs_action": 0,
        "placed": 0,
        "confirmed": 0,
        "processing": 0,
        "ready": 0,
        "shipped": 0,
    }
    for order in orders:
        if order.status in counts:
            counts[order.status] += 1
        if _queue_item_needs_action(order):
            counts["needs_action"] += 1
    return counts


def _filter_orders(
    orders: list[OrderQueueItem],
    *,
    status: QueueStatusFilter,
) -> list[OrderQueueItem]:
    if status == "all":
        return orders
    if status == "needs_action":
        return [order for order in orders if _queue_item_needs_action(order)]
    return [order for order in orders if order.status == status]


DASHBOARD_NEEDS_ACTION_LIMIT = 10


def _payment_matters(row: dict[str, Any], *, courier_dispatch: bool) -> bool:
    """True when this order's available actions can change with its payment state.

    Payment status only ever removes actions, so an order with no actions even when
    paid (terminal statuses, COD, no checkout group) never needs the payments lookup.
    """
    if row.get("cod") or not row.get("checkout_group_id"):
        return False
    fulfilment = str(row["fulfilment"])
    return bool(
        _available_vendor_actions(
            status=str(row["status"]),
            fulfilment=fulfilment,
            paid=True,
            cod=False,
            courier_dispatch=courier_dispatch and fulfilment == "delivery",
        )
    )


def _build_dashboard(
    service_client: _ServiceRoleClient,
    vendor_id: str,
    *,
    archetype: str | None = None,
    business_archetype: str | None = None,
) -> VendorDashboardResponse:
    now = datetime.now(tz=UTC)
    day_start, day_end = lusaka_day_bounds(now=now)
    lusaka_today = now.astimezone(LUSAKA_TZ).date().isoformat()

    order_rows = _load_vendor_orders(service_client, vendor_id)
    order_ids = [str(row["id"]) for row in order_rows]
    courier_dispatch = courier_dispatch_owns_shipping()

    # The payments lookup and today's confirmations are independent: run them together.
    # Only orders whose actions depend on payment are looked up, and only today's
    # confirm events are read, instead of every id the vendor ever had.
    payment_group_ids = [
        str(row["checkout_group_id"])
        for row in order_rows
        if _payment_matters(row, courier_dispatch=courier_dispatch)
    ]
    with ThreadPoolExecutor(max_workers=2) as pool:
        paid_future = pool.submit(_paid_checkout_group_ids, service_client, payment_group_ids)
        confirm_future = pool.submit(
            _load_confirm_events,
            service_client,
            order_ids,
            window=(day_start, day_end),
            to_statuses=("confirmed", "delivered"),
        )
        paid_checkout_ids = paid_future.result()
        confirm_events = confirm_future.result()

    # Counts and ordering need no line items, so build the whole queue item-less first.
    lite_items = {
        str(row["id"]): _build_queue_item(
            order_row=row,
            items=[],
            now=now,
            paid_checkout_ids=paid_checkout_ids,
            courier_dispatch=courier_dispatch,
        )
        for row in order_rows
    }
    needs_action = sort_needs_action(
        [item for item in lite_items.values() if _queue_item_needs_action(item)]
    )
    shown_ids = [item.id for item in needs_action[:DASHBOARD_NEEDS_ACTION_LIMIT]]

    # Line items are only needed for the cards shown and the orders confirmed today.
    rows_by_id = {str(row["id"]): row for row in order_rows}
    # "Customers paid" is money actually in: a prepaid order counts from its confirmation,
    # a cash order only once delivery (cash collected) is recorded; cancelled never counts.
    takings_events = [
        event
        for event in confirm_events
        if _event_counts_as_takings(event, rows_by_id.get(str(event["order_id"])))
    ]
    confirmed_today_ids = {str(event["order_id"]) for event in takings_events}
    items_by_order = _load_items_by_order(
        service_client, sorted(set(shown_ids) | confirmed_today_ids)
    )

    def _full_item(order_id: str) -> OrderQueueItem:
        return _build_queue_item(
            order_row=rows_by_id[order_id],
            items=items_by_order.get(order_id, []),
            now=now,
            paid_checkout_ids=paid_checkout_ids,
            courier_dispatch=courier_dispatch,
        )

    order_totals = {order_id: _full_item(order_id).total_ngwee for order_id in confirmed_today_ids}
    takings = compute_takings_ngwee(
        confirmed_events=takings_events,
        order_totals=order_totals,
        day_start_utc=day_start,
        day_end_utc=day_end,
    )

    return VendorDashboardResponse(
        takings_ngwee=takings,
        takings_date=lusaka_today,
        needs_action=[_full_item(order_id) for order_id in shown_ids],
        queue_counts=_queue_counts(list(lite_items.values())),
        archetype=archetype,
        business_archetype=business_archetype,
    )


@router.get("/dashboard", response_model=VendorDashboardResponse)
def get_vendor_dashboard(
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> VendorDashboardResponse:
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    archetype = vendor.get("archetype")
    business_archetype = vendor.get("business_archetype")
    return _build_dashboard(
        service_client,
        str(vendor["id"]),
        archetype=str(archetype) if isinstance(archetype, str) and archetype else None,
        business_archetype=(
            str(business_archetype)
            if isinstance(business_archetype, str) and business_archetype
            else None
        ),
    )


@router.get("/queue", response_model=list[OrderQueueItem])
def list_vendor_orders_queue(
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
    status: Annotated[QueueStatusFilter, Query()] = "needs_action",
) -> list[OrderQueueItem]:
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    order_rows = _load_vendor_orders(service_client, str(vendor["id"]))
    now = datetime.now(tz=UTC)
    courier_dispatch = courier_dispatch_owns_shipping()
    paid_checkout_ids = _paid_checkout_group_ids(
        service_client,
        [
            str(row["checkout_group_id"])
            for row in order_rows
            if _payment_matters(row, courier_dispatch=courier_dispatch)
        ],
    )

    def build(row: dict[str, Any], items: list[dict[str, Any]]) -> OrderQueueItem:
        return _build_queue_item(
            order_row=row,
            items=items,
            now=now,
            paid_checkout_ids=paid_checkout_ids,
            courier_dispatch=courier_dispatch,
        )

    # Filtering and ordering need no line items, so load them only for what is returned.
    lite_items = [build(row, []) for row in order_rows]
    filtered = _filter_orders(lite_items, status=status)
    if status == "needs_action":
        filtered = sort_needs_action(filtered)
    rows_by_id = {str(row["id"]): row for row in order_rows}
    items_by_order = _load_items_by_order(service_client, [item.id for item in filtered])
    return [build(rows_by_id[item.id], items_by_order.get(item.id, [])) for item in filtered]
