"""Read-only admin board: returns still in progress (not completed or rejected).

The ones waiting for the shop come first, oldest first, with the time left. The photos are
loaded for one return at a time, because each one needs a short-lived private link.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Protocol
from uuid import UUID

from app.core.admin_pii import can_view_full_phone, phone_for_admin
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router as admin_router
from app.routers.admin_disputes import (
    SignedEvidenceUrl,
    SlaBadge,
    compute_sla_badge,
    sign_evidence_documents,
)
from fastapi import APIRouter, Depends
from pydantic import BaseModel

boards_router = APIRouter(prefix="/boards", tags=["admin-boards"])

_IN_PROGRESS = ("requested", "approved")
_LANE_SHOP_ANSWERS = 1


class ServiceRoleClient(Protocol):
    client: Any


class ReturnBoardRow(BaseModel):
    id: UUID
    status: str
    lane: int
    order_id: UUID | None = None
    item_title: str | None = None
    item_total_ngwee: int = 0
    photo_count: int = 0
    customer_display_name: str | None = None
    customer_phone: str | None = None
    vendor_display_name: str | None = None
    created_at: datetime
    # Only while the shop still has to answer.
    sla_badge: SlaBadge | None = None
    age_hours: float


class ReturnsBoardOut(BaseModel):
    items: list[ReturnBoardRow]


class ReturnPhotosOut(BaseModel):
    photos: list[SignedEvidenceUrl]
    photos_available: bool


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    text = str(value or "").replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return datetime.now(UTC)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _rows(response: Any) -> list[dict[str, Any]]:
    data = response.data if isinstance(response.data, list) else []
    return [row for row in data if isinstance(row, dict)]


def _by_id(client: Any, table: str, columns: str, ids: set[str]) -> dict[str, dict[str, Any]]:
    if not ids:
        return {}
    rows = _rows(client.table(table).select(columns).in_("id", sorted(ids)).execute())
    return {str(row["id"]): row for row in rows}


def _paths(row: dict[str, Any]) -> list[str]:
    raw = row.get("evidence_paths")
    return [str(path) for path in raw] if isinstance(raw, list) else []


def _item(row: dict[str, Any]) -> dict[str, Any]:
    raw = row.get("order_items")
    return raw if isinstance(raw, dict) else {}


@boards_router.get("/returns", response_model=ReturnsBoardOut)
def returns_in_progress_board(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> ReturnsBoardOut:
    client = service_client.client
    rows = _rows(
        client.table("returns")
        .select(
            "id, status, lane, created_at, evidence_paths, "
            "order_items(order_id, title_snapshot, qty, unit_price_ngwee)"
        )
        .in_("status", list(_IN_PROGRESS))
        # Only a faulty or wrong item (lane 1) waits for the shop's answer: those must fit
        # first, "requested" before "approved". A change of mind is refunded at once.
        .order("lane", desc=False)
        .order("status", desc=True)
        .order("created_at", desc=False)
        .limit(100)
        .execute()
    )
    order_ids = {str(_item(row)["order_id"]) for row in rows if _item(row).get("order_id")}
    orders = _by_id(client, "orders", "id, customer_id, vendor_id", order_ids)
    customers = _by_id(
        client,
        "profiles",
        "id, phone, display_name",
        {str(order["customer_id"]) for order in orders.values()},
    )
    vendors = _by_id(
        client,
        "vendors",
        "id, display_name",
        {str(order["vendor_id"]) for order in orders.values()},
    )
    full_phone = can_view_full_phone(current_user, service_client)

    items: list[ReturnBoardRow] = []
    for row in rows:
        item = _item(row)
        order = orders.get(str(item.get("order_id")), {})
        customer = customers.get(str(order.get("customer_id")), {})
        vendor = vendors.get(str(order.get("vendor_id")), {})
        title = item.get("title_snapshot")
        created_at = _parse_timestamp(row.get("created_at"))
        badge, age_hours = compute_sla_badge(created_at)
        lane = int(row.get("lane") or 1)
        waiting = lane == _LANE_SHOP_ANSWERS and row.get("status") == "requested"
        items.append(
            ReturnBoardRow(
                id=row["id"],
                status=str(row.get("status") or ""),
                lane=lane,
                order_id=item.get("order_id") or None,
                item_title=title.strip() if isinstance(title, str) and title.strip() else None,
                item_total_ngwee=int(item.get("qty") or 0) * int(item.get("unit_price_ngwee") or 0),
                photo_count=len(_paths(row)),
                customer_display_name=customer.get("display_name") or None,
                customer_phone=phone_for_admin(customer.get("phone"), full=full_phone),
                vendor_display_name=vendor.get("display_name") or None,
                created_at=created_at,
                sla_badge=badge if waiting else None,
                age_hours=round(age_hours, 2),
            )
        )
    return ReturnsBoardOut(items=items)


@boards_router.get("/returns/{return_id}/photos", response_model=ReturnPhotosOut)
def return_photos(
    return_id: UUID,
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> ReturnPhotosOut:
    """Five-minute links to the photos the buyer sent with one return."""
    client = service_client.client
    found = _rows(
        client.table("returns")
        .select("id, evidence_paths, order_items(order_id)")
        .eq("id", str(return_id))
        .limit(1)
        .execute()
    )
    order_id = str(_item(found[0]).get("order_id") or "") if found else ""
    order = _by_id(client, "orders", "id, customer_id", {order_id} if order_id else set()).get(
        order_id
    )
    if order is None:
        raise AppError(code="not_found", message="Return not found", http_status=404)
    photos, available = sign_evidence_documents(
        service_client,
        _paths(found[0]),
        order_id=order_id,
        customer_id=str(order["customer_id"]),
    )
    return ReturnPhotosOut(photos=photos, photos_available=available)


admin_router.include_router(boards_router)
