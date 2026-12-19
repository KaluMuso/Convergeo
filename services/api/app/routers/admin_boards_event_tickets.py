"""Read-only admin board: published events with ticket sales counts per tier."""

from __future__ import annotations

from collections import defaultdict
from typing import Annotated, Any, Protocol
from uuid import UUID

from app.deps import get_supabase_client
from app.routers.admin_base import router as admin_router
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

boards_router = APIRouter(prefix="/boards", tags=["admin-boards"])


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


@boards_router.get("/event-ticket-sales", response_model=EventTicketSalesBoardOut)
def event_ticket_sales_board(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> EventTicketSalesBoardOut:
    types_resp = (
        service_client.client.table("ticket_types")
        .select("id, event_id, name, price_ngwee, kind, events!inner(id, title, status)")
        .in_("events.status", ["published", "completed"])
        .execute()
    )
    type_rows = types_resp.data if isinstance(types_resp.data, list) else []
    if not type_rows:
        return EventTicketSalesBoardOut(events=[])

    type_ids = [str(row["id"]) for row in type_rows if isinstance(row, dict) and row.get("id")]
    sold_by_type: dict[str, int] = defaultdict(int)
    if type_ids:
        tickets_resp = (
            service_client.client.table("tickets")
            .select("ticket_type_id, status")
            .in_("ticket_type_id", type_ids)
            .neq("status", "void")
            .execute()
        )
        for ticket in tickets_resp.data or []:
            if isinstance(ticket, dict) and ticket.get("ticket_type_id"):
                sold_by_type[str(ticket["ticket_type_id"])] += 1

    events_map: dict[str, EventTicketSalesRow] = {}
    for row in type_rows:
        if not isinstance(row, dict):
            continue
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