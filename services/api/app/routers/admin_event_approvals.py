"""Admin queue of events waiting to go live.

Not in ``ROUTE_PERMISSIONS``: only a full admin (admin or superadmin) may see or decide
these, never a limited ``rbac_*`` role or a moderator (King, 25 Dec 2026).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
from app.core.auth import CurrentUser, require_role
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router
from app.routers.organiser_events import assert_event_ready_to_publish
from app.schemas.base import StrictModel
from app.services.events.approval import (
    TABLE,
    load_approvals,
    load_event_content,
    record_decision,
    review_version,
    take_off_sale_for_approval,
)
from app.services.kyc.state_machine import ServiceRoleClient
from fastapi import Depends
from pydantic import BaseModel, Field, StringConstraints

QUEUE_PAGE = 20
DATES_SHOWN = 100


class ApprovalDate(BaseModel):
    starts_at: datetime
    ends_at: datetime | None = None
    capacity: int


class ApprovalTicketType(BaseModel):
    name: str
    price_ngwee: int
    qty_cap: int | None = None
    early_bird_price_ngwee: int | None = None
    early_bird_until: datetime | None = None
    perks: str | None = None
    lowest_group_price_ngwee: int | None = None


class ApprovalItem(BaseModel):
    event_id: UUID
    version: str
    submitted_at: datetime
    was_live: bool
    title: str
    description: str | None = None
    images: list[str]
    organiser_name: str
    visibility: str
    venue: str | None = None
    landmark: str | None = None
    city: str | None = None
    lat: float | None = None
    lng: float | None = None
    age_restriction: int | None = None
    terms: str | None = None
    dates: list[ApprovalDate]
    date_count: int
    ticket_types: list[ApprovalTicketType]


class ApprovalQueue(BaseModel):
    items: list[ApprovalItem]
    total: int


class ApproveBody(StrictModel):
    #: The version from the queue: approves what was on screen and nothing newer.
    version: str = Field(min_length=64, max_length=64)


class SendBackBody(ApproveBody):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)]


class DecisionResponse(BaseModel):
    event_id: UUID
    state: str


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _item(queued: dict[str, Any], content: dict[str, Any], organiser: str) -> ApprovalItem:
    event = content["event"]
    images = event.get("images")
    group_prices: dict[str, int] = {}
    for tier in content["tiers"]:
        key, price = str(tier["ticket_type_id"]), int(tier["price_ngwee"])
        group_prices[key] = min(price, group_prices.get(key, price))
    return ApprovalItem(
        event_id=event["id"],
        version=review_version(content),
        submitted_at=queued["submitted_at"],
        was_live=bool(queued.get("was_live")),
        title=str(event.get("title") or ""),
        description=_text(event.get("description")),
        images=[url for url in images if _text(url)] if isinstance(images, list) else [],
        organiser_name=organiser,
        visibility=str(event.get("visibility") or "public"),
        venue=_text(event.get("venue")),
        landmark=_text(event.get("landmark")),
        city=_text(event.get("city")),
        lat=event.get("lat"),
        lng=event.get("lng"),
        age_restriction=event.get("age_restriction"),
        terms=_text(event.get("terms")),
        dates=[
            ApprovalDate(
                starts_at=row["starts_at"],
                ends_at=row.get("ends_at"),
                capacity=int(row.get("capacity") or 0),
            )
            for row in content["instances"][:DATES_SHOWN]
        ],
        date_count=len(content["instances"]),
        ticket_types=[
            ApprovalTicketType(
                name=str(row.get("name") or ""),
                price_ngwee=int(row.get("price_ngwee") or 0),
                qty_cap=row.get("qty_cap"),
                early_bird_price_ngwee=row.get("early_bird_price_ngwee"),
                early_bird_until=row.get("early_bird_until"),
                perks=_text(row.get("perks")),
                lowest_group_price_ngwee=group_prices.get(str(row["id"])),
            )
            for row in content["ticket_types"]
        ],
    )


@router.get("/event-approvals", response_model=ApprovalQueue)
def list_event_approvals(
    _actor: Annotated[CurrentUser, Depends(require_role("admin", "superadmin"))],
    service: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> ApprovalQueue:
    """Longest-waiting first. An event that was cancelled while waiting is left out."""
    client = service.client
    queued = _rows(
        client.table(TABLE)
        .select("event_id, submitted_at, was_live")
        .eq("state", "pending")
        .order("submitted_at")
        .limit(1000)
        .execute()
    )
    drafts = {
        str(row["id"]): row
        for start in range(0, len(queued), 100)
        for row in _rows(
            client.table("events")
            .select("id, organiser_vendor_id")
            .in_("id", [str(row["event_id"]) for row in queued[start : start + 100]])
            .eq("status", "draft")
            .execute()
        )
    }
    waiting = [row for row in queued if str(row["event_id"]) in drafts]
    page = waiting[:QUEUE_PAGE]
    vendor_ids = {str(drafts[str(row["event_id"])]["organiser_vendor_id"]) for row in page}
    names = (
        {
            str(row["id"]): str(row.get("display_name") or "")
            for row in _rows(
                client.table("vendors")
                .select("id, display_name")
                .in_("id", sorted(vendor_ids))
                .execute()
            )
        }
        if vendor_ids
        else {}
    )
    items = []
    for row in page:
        content = load_event_content(client, str(row["event_id"]))
        if content is not None:
            organiser = names.get(str(content["event"]["organiser_vendor_id"]), "")
            items.append(_item(row, content, organiser))
    return ApprovalQueue(items=items, total=len(waiting))


def _changed() -> AppError:
    return AppError(
        code="event_changed_since_review",
        message="This event changed or was already decided. Reload and look again.",
        http_status=409,
    )


def _content_as_reviewed(client: Any, event_id: str, version: str) -> dict[str, Any]:
    content = load_event_content(client, event_id)
    if content is None:
        raise AppError(code="not_found", message="Event not found", http_status=404)
    if content["event"].get("status") != "draft" or review_version(content) != version:
        raise _changed()
    return content


@router.post("/event-approvals/{event_id}/approve", response_model=DecisionResponse)
def approve_event(
    event_id: UUID,
    body: ApproveBody,
    actor: Annotated[CurrentUser, Depends(require_role("admin", "superadmin"))],
    service: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> DecisionResponse:
    client, key = service.client, str(event_id)
    content = _content_as_reviewed(client, key, body.version)
    assert_event_ready_to_publish(service, key)
    was_live = bool((load_approvals(client, [key]).get(key) or {}).get("was_live"))
    if not record_decision(client, key, state="approved", actor_id=actor.id):
        raise _changed()
    try:
        published = _rows(
            client.table("events")
            .update({"status": "published"})
            .eq("id", key)
            .eq("status", "draft")
            .execute()
        )
    except Exception:
        # Back in the queue, or it would be approved and yet never live.
        take_off_sale_for_approval(client, key, was_live=was_live)
        raise
    if not published:
        raise _changed()
    recorder.record(
        action="admin.events.approve",
        entity_type="event",
        entity_id=key,
        before={"status": "draft"},
        after={"status": "published", "title": content["event"].get("title")},
    )
    # An organiser edit that landed between the check above and going live was not reviewed.
    live = load_event_content(client, key)
    if live is None or review_version(live) != body.version:
        take_off_sale_for_approval(client, key)
        raise _changed()
    return DecisionResponse(event_id=event_id, state="approved")


@router.post("/event-approvals/{event_id}/send-back", response_model=DecisionResponse)
def send_event_back(
    event_id: UUID,
    body: SendBackBody,
    actor: Annotated[CurrentUser, Depends(require_role("admin", "superadmin"))],
    service: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> DecisionResponse:
    client, key, reason = service.client, str(event_id), body.reason
    _content_as_reviewed(client, key, body.version)
    if not record_decision(
        client, key, state="changes_requested", actor_id=actor.id, reason=reason
    ):
        raise _changed()
    recorder.record(
        action="admin.events.send_back",
        entity_type="event",
        entity_id=key,
        before={"approval": "pending"},
        after={"approval": "changes_requested"},
        reason=reason,
    )
    return DecisionResponse(event_id=event_id, state="changes_requested")
