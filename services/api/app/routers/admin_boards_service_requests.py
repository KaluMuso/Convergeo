"""Read-only admin board: open RFQ jobs and quote counts."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Protocol
from uuid import UUID

from app.deps import get_supabase_client
from app.routers.admin_base import router as admin_router
from fastapi import APIRouter, Depends
from pydantic import BaseModel

boards_router = APIRouter(prefix="/boards", tags=["admin-boards"])

_OPEN = ("open", "quoted")


class ServiceRoleClient(Protocol):
    client: Any


class ServiceRequestRow(BaseModel):
    id: UUID
    category: str | None = None
    status: str
    quote_count: int = 0
    preferred_date: str | None = None
    created_at: datetime


class ServiceRequestsBoardOut(BaseModel):
    items: list[ServiceRequestRow]


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    text = str(value or "").replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return datetime.now(UTC)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


@boards_router.get("/service-requests", response_model=ServiceRequestsBoardOut)
def service_requests_board(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> ServiceRequestsBoardOut:
    jobs_resp = (
        service_client.client.table("jobs")
        .select("id, category, status, preferred_date, created_at")
        .in_("status", list(_OPEN))
        .order("created_at", desc=True)
        .limit(100)
        .execute()
    )
    jobs = jobs_resp.data if isinstance(jobs_resp.data, list) else []
    job_ids = [str(job["id"]) for job in jobs if isinstance(job, dict) and job.get("id")]
    quotes_by_job: dict[str, int] = {}
    if job_ids:
        quotes_resp = (
            service_client.client.table("job_quotes")
            .select("job_id")
            .in_("job_id", job_ids)
            .execute()
        )
        for quote in quotes_resp.data or []:
            if isinstance(quote, dict) and quote.get("job_id"):
                key = str(quote["job_id"])
                quotes_by_job[key] = quotes_by_job.get(key, 0) + 1
    items: list[ServiceRequestRow] = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        job_key = str(job["id"])
        preferred = job.get("preferred_date")
        items.append(
            ServiceRequestRow(
                id=job["id"],
                category=str(job.get("category")) if job.get("category") else None,
                status=str(job.get("status") or ""),
                quote_count=quotes_by_job.get(job_key, 0),
                preferred_date=str(preferred) if preferred else None,
                created_at=_parse_timestamp(job.get("created_at")),
            )
        )
    return ServiceRequestsBoardOut(items=items)


admin_router.include_router(boards_router)