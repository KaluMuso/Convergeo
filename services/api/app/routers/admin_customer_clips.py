"""M17 admin — customer clip moderation queue, reports, guarded transitions."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Final, Protocol

from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
from app.core.auth import CurrentUser, require_role
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router as admin_router
from app.services.clips import customer_eligibility, customer_state_machine
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

customer_clips_router = APIRouter(prefix="/customer-clips", tags=["admin-customer-clips"])

CLIPS_TABLE: Final = "customer_clips"
REPORTS_TABLE: Final = "customer_clip_reports"
CONSENTS_TABLE: Final = "customer_clip_consents"

MAX_REASON_LEN: Final = 1_000
REVIEW_SLA = timedelta(hours=24)
REPORT_SLA = timedelta(hours=24)
STRIKE_THRESHOLD: Final = 3
STRIKE_WINDOW = timedelta(days=90)
SUSPENSION_DURATION = timedelta(days=90)


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


class ClipQueueItem(BaseModel):
    clip_id: str
    owner_user_id: str
    status: str
    caption: str | None
    poster_url: str | None
    duration_s: int | None
    created_at: str | None
    age_hours: float
    sla_breached: bool
    repeat_offender_count: int
    media_ready: bool


class ClipQueueResponse(BaseModel):
    items: list[ClipQueueItem]


class ReasonRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=MAX_REASON_LEN)


class NoteRequest(BaseModel):
    note: str | None = Field(default=None, max_length=MAX_REASON_LEN)


class ClipActionResponse(BaseModel):
    clip_id: str
    status: str
    owner_suspended: bool = False


class ReportItem(BaseModel):
    report_id: str
    clip_id: str
    clip_status: str
    reason: str
    created_at: str | None
    age_hours: float
    sla_breached: bool


class ReportQueueResponse(BaseModel):
    items: list[ReportItem]


class ReportActionResponse(BaseModel):
    report_id: str
    clip_id: str
    outcome: str
    clip_status: str
    owner_suspended: bool = False


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def _table(service_client: ServiceRoleClient, name: str) -> Any:
    return service_client.client.table(name)


def _parse_ts(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None


def _age_hours(value: Any, *, now: datetime | None = None) -> float:
    stamp = _parse_ts(value)
    if stamp is None:
        return 0.0
    reference = now or datetime.now(UTC)
    return max(0.0, (reference - stamp).total_seconds() / 3600.0)


def _load_clip(service_client: ServiceRoleClient, clip_id: str) -> dict[str, Any]:
    rows = _rows(
        _table(service_client, CLIPS_TABLE).select("*").eq("id", clip_id).maybe_single().execute()
    )
    if not rows:
        raise AppError(
            code="customer_clip_not_found",
            message="Clip not found",
            http_status=404,
            details={"clip_id": clip_id},
        )
    return rows[0]


def _strike_count(
    service_client: ServiceRoleClient, owner_user_id: str, *, now: datetime | None = None
) -> int:
    reference = now or datetime.now(UTC)
    since = (reference - STRIKE_WINDOW).isoformat()
    rows = _rows(
        _table(service_client, CLIPS_TABLE)
        .select("id")
        .eq("owner_user_id", owner_user_id)
        .eq("status", customer_state_machine.TAKEN_DOWN)
        .gte("taken_down_at", since)
        .execute()
    )
    return len(rows)


def _maybe_suspend_owner(
    service_client: ServiceRoleClient, *, owner_user_id: str, now: datetime | None = None
) -> bool:
    if _strike_count(service_client, owner_user_id, now=now) < STRIKE_THRESHOLD:
        return False
    until = (now or datetime.now(UTC)) + SUSPENSION_DURATION
    _table(service_client, CONSENTS_TABLE).upsert(
        {
            "user_id": owner_user_id,
            "guidelines_version": customer_eligibility.CURRENT_GUIDELINES_VERSION,
            "clips_suspended_until": until.isoformat(),
        },
        on_conflict="user_id",
    ).execute()
    return True


def _takedown(
    service_client: ServiceRoleClient,
    *,
    clip: dict[str, Any],
    reason: str,
    actor_id: str,
    recorder: AdminAuditRecorder,
    action: str,
    extra_after: dict[str, Any] | None = None,
) -> tuple[str, bool]:
    clip_id = str(clip["id"])
    owner_id = str(clip.get("owner_user_id") or "")
    before = {"status": clip.get("status")}
    if str(clip.get("status")) == customer_state_machine.TAKEN_DOWN:
        status = customer_state_machine.TAKEN_DOWN
    else:
        status = customer_state_machine.take_down(
            service_client, clip_id=clip_id, reason=reason, actor_id=actor_id
        )
    suspended = _maybe_suspend_owner(service_client, owner_user_id=owner_id)
    after: dict[str, Any] = {
        "status": status,
        "reason": reason,
        "owner_suspended": suspended,
        **(extra_after or {}),
    }
    if not recorder.is_recorded:
        recorder.record(
            action=action,
            entity_type="customer_clip",
            entity_id=clip_id,
            before=before,
            after=after,
        )
    return status, suspended


@customer_clips_router.get("", response_model=ClipQueueResponse)
def list_queue(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    status: Annotated[str, Query()] = customer_state_machine.PENDING,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> ClipQueueResponse:
    now = datetime.now(UTC)
    rows = _rows(
        _table(service_client, CLIPS_TABLE)
        .select("*")
        .eq("status", status)
        .order("created_at")
        .limit(limit)
        .execute()
    )
    items: list[ClipQueueItem] = []
    strikes: dict[str, int] = {}
    for clip in rows:
        owner_id = str(clip.get("owner_user_id") or "")
        if owner_id not in strikes:
            strikes[owner_id] = _strike_count(service_client, owner_id, now=now)
        age = _age_hours(clip.get("created_at"), now=now)
        items.append(
            ClipQueueItem(
                clip_id=str(clip["id"]),
                owner_user_id=owner_id,
                status=str(clip.get("status") or ""),
                caption=clip.get("caption"),
                poster_url=clip.get("poster_url"),
                duration_s=clip.get("duration_s"),
                created_at=str(clip["created_at"]) if clip.get("created_at") else None,
                age_hours=round(age, 2),
                sla_breached=age > REVIEW_SLA.total_seconds() / 3600.0,
                repeat_offender_count=strikes[owner_id],
                media_ready=not customer_eligibility.media_problems(clip),
            )
        )
    return ClipQueueResponse(items=items)


@customer_clips_router.get("/reports", response_model=ReportQueueResponse)
def list_reports(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> ReportQueueResponse:
    now = datetime.now(UTC)
    reports = _rows(
        _table(service_client, REPORTS_TABLE).select("*").order("created_at").limit(limit).execute()
    )
    items: list[ReportItem] = []
    for report in reports:
        clip_id = str(report.get("clip_id") or "")
        clip_rows = _rows(
            _table(service_client, CLIPS_TABLE)
            .select("status")
            .eq("id", clip_id)
            .maybe_single()
            .execute()
        )
        clip_status = str(clip_rows[0].get("status")) if clip_rows else "unknown"
        age = _age_hours(report.get("created_at"), now=now)
        items.append(
            ReportItem(
                report_id=str(report["id"]),
                clip_id=clip_id,
                clip_status=clip_status,
                reason=str(report.get("reason") or ""),
                created_at=str(report["created_at"]) if report.get("created_at") else None,
                age_hours=round(age, 2),
                sla_breached=age > REPORT_SLA.total_seconds() / 3600.0,
            )
        )
    return ReportQueueResponse(items=items)


@customer_clips_router.post("/{clip_id}/approve", response_model=ClipActionResponse)
def approve_clip(
    clip_id: str,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> ClipActionResponse:
    clip = _load_clip(service_client, clip_id)
    before = {"status": clip.get("status")}
    if str(clip.get("status")) == customer_state_machine.PUBLISHED:
        return ClipActionResponse(clip_id=clip_id, status=customer_state_machine.PUBLISHED)
    problems = customer_eligibility.media_problems(clip)
    if problems:
        raise AppError(
            code="customer_clip_media_not_ready",
            message="Clip media is not ready to publish",
            http_status=422,
            details={"problems": problems},
        )
    status = customer_state_machine.publish(
        service_client, clip_id=clip_id, actor_id=current_user.id
    )
    recorder.record(
        action="admin.customer_clips.approve",
        entity_type="customer_clip",
        entity_id=clip_id,
        before=before,
        after={"status": status},
    )
    return ClipActionResponse(clip_id=clip_id, status=status)


@customer_clips_router.post("/{clip_id}/reject", response_model=ClipActionResponse)
def reject_clip(
    clip_id: str,
    body: ReasonRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> ClipActionResponse:
    clip = _load_clip(service_client, clip_id)
    before = {"status": clip.get("status")}
    status = customer_state_machine.reject(
        service_client, clip_id=clip_id, reason=body.reason, actor_id=current_user.id
    )
    recorder.record(
        action="admin.customer_clips.reject",
        entity_type="customer_clip",
        entity_id=clip_id,
        before=before,
        after={"status": status, "reason": body.reason},
    )
    return ClipActionResponse(clip_id=clip_id, status=status)


@customer_clips_router.post("/{clip_id}/takedown", response_model=ClipActionResponse)
def takedown_clip(
    clip_id: str,
    body: ReasonRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> ClipActionResponse:
    clip = _load_clip(service_client, clip_id)
    status, suspended = _takedown(
        service_client,
        clip=clip,
        reason=body.reason,
        actor_id=current_user.id,
        recorder=recorder,
        action="admin.customer_clips.takedown",
    )
    return ClipActionResponse(clip_id=clip_id, status=status, owner_suspended=suspended)


def _load_report(service_client: ServiceRoleClient, report_id: str) -> dict[str, Any]:
    rows = _rows(
        _table(service_client, REPORTS_TABLE)
        .select("*")
        .eq("id", report_id)
        .maybe_single()
        .execute()
    )
    if not rows:
        raise AppError(
            code="customer_clip_report_not_found",
            message="Report not found",
            http_status=404,
            details={"report_id": report_id},
        )
    return rows[0]


@customer_clips_router.post("/reports/{report_id}/dismiss", response_model=ReportActionResponse)
def dismiss_report(
    report_id: str,
    body: NoteRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> ReportActionResponse:
    report = _load_report(service_client, report_id)
    clip_id = str(report.get("clip_id") or "")
    clip = _load_clip(service_client, clip_id)
    recorder.record(
        action="admin.customer_clips.report_dismiss",
        entity_type="customer_clip_report",
        entity_id=report_id,
        before={"clip_status": clip.get("status")},
        after={"outcome": "dismissed", "note": body.note},
    )
    _table(service_client, REPORTS_TABLE).delete().eq("id", report_id).execute()
    return ReportActionResponse(
        report_id=report_id,
        clip_id=clip_id,
        outcome="dismissed",
        clip_status=str(clip.get("status") or ""),
    )


@customer_clips_router.post("/reports/{report_id}/uphold", response_model=ReportActionResponse)
def uphold_report(
    report_id: str,
    body: NoteRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> ReportActionResponse:
    report = _load_report(service_client, report_id)
    clip_id = str(report.get("clip_id") or "")
    clip = _load_clip(service_client, clip_id)
    reason = f"report_upheld:{body.note or 'policy'}"[:MAX_REASON_LEN]
    status, suspended = _takedown(
        service_client,
        clip=clip,
        reason=reason,
        actor_id=current_user.id,
        recorder=recorder,
        action="admin.customer_clips.report_uphold",
        extra_after={"report_id": report_id, "note": body.note},
    )
    _table(service_client, REPORTS_TABLE).delete().eq("id", report_id).execute()
    return ReportActionResponse(
        report_id=report_id,
        clip_id=clip_id,
        outcome="upheld",
        clip_status=status,
        owner_suspended=suspended,
    )


admin_router.include_router(customer_clips_router)