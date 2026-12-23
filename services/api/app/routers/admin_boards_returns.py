"""Read-only admin board: returns still in progress (not completed or rejected)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Protocol
from uuid import UUID

from app.deps import get_supabase_client
from app.routers.admin_base import router as admin_router
from fastapi import APIRouter, Depends
from pydantic import BaseModel

boards_router = APIRouter(prefix="/boards", tags=["admin-boards"])

_IN_PROGRESS = ("requested", "approved")


class ServiceRoleClient(Protocol):
    client: Any


class ReturnBoardRow(BaseModel):
    id: UUID
    status: str
    lane: int
    order_id: UUID | None = None
    item_title: str | None = None
    created_at: datetime


class ReturnsBoardOut(BaseModel):
    items: list[ReturnBoardRow]


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    text = str(value or "").replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return datetime.now(UTC)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


@boards_router.get("/returns", response_model=ReturnsBoardOut)
def returns_in_progress_board(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> ReturnsBoardOut:
    response = (
        service_client.client.table("returns")
        .select("id, status, lane, created_at, order_items(order_id, title_snapshot)")
        .in_("status", list(_IN_PROGRESS))
        .order("created_at", desc=True)
        .limit(100)
        .execute()
    )
    rows = response.data if isinstance(response.data, list) else []
    items: list[ReturnBoardRow] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        order_id: UUID | None = None
        item_title: str | None = None
        item_raw = row.get("order_items")
        if isinstance(item_raw, dict):
            raw_oid = item_raw.get("order_id")
            if raw_oid:
                order_id = raw_oid
            title = item_raw.get("title_snapshot")
            if isinstance(title, str) and title.strip():
                item_title = title.strip()
        items.append(
            ReturnBoardRow(
                id=row["id"],
                status=str(row.get("status") or ""),
                lane=int(row.get("lane") or 1),
                order_id=order_id,
                item_title=item_title,
                created_at=_parse_timestamp(row.get("created_at")),
            )
        )
    return ReturnsBoardOut(items=items)


admin_router.include_router(boards_router)
