"""Read-only admin board: published events with ticket sales counts per tier."""

from __future__ import annotations

from typing import Annotated, Any, Protocol
from uuid import UUID

from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router as admin_router
from app.services.db_chunk import POSTGREST_PAGE_SIZE
from app.services.orders.audit import run_sql_script
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

boards_router = APIRouter(prefix="/boards", tags=["admin-boards"])

_POSTGREST_MAX_PAGES = 100


class ServiceRoleClient(Protocol):
    client: Any


class TierSalesRow(BaseModel):
    ticket_type_id: UUID
    tier_name: str
    price_ngwee: int
    kind: str
    sold: int = 0


class EventTicketSalesRow(BaseModel):
    event_id: UUID
    title: str
    status: str
    tiers: list[TierSalesRow] = Field(default_factory=list)
    tickets_sold: int = 0


class EventTicketSalesBoardOut(BaseModel):
    events: list[EventTicketSalesRow]


def _sold_counts_by_ticket_type() -> dict[str, int]:
    """Non-void sales per ticket type for published/completed events (SQL aggregate).

    PostgREST row selects are capped at ``max_rows`` (1,000 on Supabase) — same seam as
    ``admin_dashboards._sql_counts`` (1B-02).
    """
    script = """
SELECT t.ticket_type_id::text || '|' || count(*)::text
FROM public.tickets t
INNER JOIN public.ticket_types tt ON tt.id = t.ticket_type_id
INNER JOIN public.events e ON e.id = tt.event_id
WHERE t.status <> 'void'
  AND e.status IN ('published', 'completed')
GROUP BY t.ticket_type_id;
"""
    result = run_sql_script(script)
    if not result.ok:
        raise AppError(
            code="board_query_failed",
            message="Failed to compute event ticket sales counts",
            http_status=500,
            details={"error": result.error},
        )
    sold: dict[str, int] = {}
    for row in result.rows:
        if not row.strip():
            continue
        type_id, count_text = row.split("|", 1)
        sold[type_id] = int(count_text)
    return sold


def _fetch_ticket_types_for_board(client: Any) -> list[dict[str, Any]]:
    """All ticket types for published/completed events, paginated past PostgREST caps."""
    merged: list[dict[str, Any]] = []
    offset = 0
    for _page in range(_POSTGREST_MAX_PAGES):
        response = (
            client.table("ticket_types")
            .select("id, event_id, name, price_ngwee, kind, events!inner(id, title, status)")
            .in_("events.status", ["published", "completed"])
            .order("id")
            .range(offset, offset + POSTGREST_PAGE_SIZE - 1)
            .execute()
        )
        batch = response.data if isinstance(response.data, list) else []
        dict_rows = [row for row in batch if isinstance(row, dict)]
        if not dict_rows:
            break
        merged.extend(dict_rows)
        if len(dict_rows) < POSTGREST_PAGE_SIZE:
            break
        offset += POSTGREST_PAGE_SIZE
    else:
        raise AppError(
            code="board_query_failed",
            message="Ticket type catalog exceeds pagination cap",
            http_status=500,
        )
    return merged


@boards_router.get("/event-ticket-sales", response_model=EventTicketSalesBoardOut)
def event_ticket_sales_board(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> EventTicketSalesBoardOut:
    type_rows = _fetch_ticket_types_for_board(service_client.client)
    if not type_rows:
        return EventTicketSalesBoardOut(events=[])

    sold_by_type = _sold_counts_by_ticket_type()

    events_map: dict[str, EventTicketSalesRow] = {}
    for row in type_rows:
        event_raw = row.get("events")
        if not isinstance(event_raw, dict):
            continue
        event_key = str(event_raw["id"])
        sold = sold_by_type.get(str(row["id"]), 0)
        if sold <= 0:
            continue
        if event_key not in events_map:
            events_map[event_key] = EventTicketSalesRow(
                event_id=event_raw["id"],
                title=str(event_raw.get("title") or ""),
                status=str(event_raw.get("status") or ""),
            )
        tier = TierSalesRow(
            ticket_type_id=row["id"],
            tier_name=str(row.get("name") or ""),
            price_ngwee=int(row.get("price_ngwee") or 0),
            kind=str(row.get("kind") or "fixed"),
            sold=sold,
        )
        events_map[event_key].tiers.append(tier)
        events_map[event_key].tickets_sold += sold

    events = sorted(events_map.values(), key=lambda event: event.title.lower())
    return EventTicketSalesBoardOut(events=events)


admin_router.include_router(boards_router)
