"""Read-only admin board: open RFQ jobs and quote counts."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Protocol
from uuid import UUID

from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router as admin_router
from app.services.orders.audit import run_sql_script, sql_literal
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


def _quote_counts_by_job(job_ids: list[str]) -> dict[str, int]:
    """Per-job quote totals via SQL aggregate (not PostgREST row select).

    PostgREST selects are capped at ``max_rows`` (1,000 on Supabase) and silently
    under-count when a single job has more quotes than the cap.
    """
    if not job_ids:
        return {}
    id_list = ", ".join(sql_literal(job_id) for job_id in job_ids)
    script = f"""
SELECT job_id::text, count(*)::text
FROM public.job_quotes
WHERE job_id IN ({id_list})
GROUP BY job_id;
"""
    result = run_sql_script(script)
    if not result.ok:
        raise AppError(
            code="service_requests_board_failed",
            message="Failed to compute quote counts",
            http_status=500,
            details={"error": result.error},
        )
    counts: dict[str, int] = {}
    for row in result.rows:
        parts = row.split("|", 1)
        if len(parts) == 2 and parts[0]:
            counts[parts[0]] = int(parts[1] or "0")
    return counts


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
    quotes_by_job = _quote_counts_by_job(job_ids)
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
