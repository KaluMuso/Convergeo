"""Admin review queue for weekly vendor coach drafts."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
from app.core.auth import CurrentUser, get_current_user
from app.core.ratelimit import bump_rate_counter, raise_rate_limited
from app.core.ratelimit_policies import ADMIN_WRITE
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router as admin_router
from app.routers.vendor_sourcing import rows_of
from app.schemas.base import StrictModel
from app.services.kyc.state_machine import ServiceRoleClient
from app.services.vendor_coach.send import send_approved_coach_draft
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

drafts_router = APIRouter(prefix="/vendor-coach/drafts", tags=["admin-vendor-coach"])

DraftStatus = Literal["pending_review", "approved", "rejected", "sent"]
FLAG_SEND = "vendor_coach_send"


class CoachDraftOut(BaseModel):
    id: str
    vendor_id: str
    vendor_name: str | None = None
    owner_user_id: str
    period_key: str
    subject: str
    body_text: str
    ai_polished: bool
    status: DraftStatus
    stats: dict[str, Any] = Field(default_factory=dict)
    created_at: str | None = None


class DecisionBody(StrictModel):
    decision: Literal["approve", "reject"]


def _limit(client: Any, actor_id: str) -> None:
    allowed, retry_after = bump_rate_counter(
        scope=ADMIN_WRITE.scope,
        key=f"vendor-coach:{actor_id}",
        window=ADMIN_WRITE.window,
        limit=ADMIN_WRITE.limit,
        client=client,
    )
    if not allowed:
        raise_rate_limited(retry_after=retry_after, message_key="admin.common.rateLimited")


def _flag_send_enabled(client: Any) -> bool:
    response = (
        client.table("feature_flags")
        .select("enabled")
        .eq("flag", FLAG_SEND)
        .maybe_single()
        .execute()
    )
    data = response.data if response is not None else None
    return bool(isinstance(data, dict) and data.get("enabled"))


def _vendor_names(client: Any, vendor_ids: set[str]) -> dict[str, str]:
    if not vendor_ids:
        return {}
    return {
        str(row["id"]): str(row.get("display_name") or "")
        for row in rows_of(
            client.table("vendors")
            .select("id, display_name")
            .in_("id", sorted(vendor_ids))
            .execute()
        )
    }


def _draft_out(row: dict[str, Any], vendor_name: str | None) -> CoachDraftOut:
    return CoachDraftOut(
        id=str(row["id"]),
        vendor_id=str(row["vendor_id"]),
        vendor_name=vendor_name,
        owner_user_id=str(row["owner_user_id"]),
        period_key=str(row["period_key"]),
        subject=str(row.get("subject") or ""),
        body_text=str(row.get("body_text") or ""),
        ai_polished=bool(row.get("ai_polished")),
        status=row["status"],
        stats=row.get("stats") if isinstance(row.get("stats"), dict) else {},
        created_at=str(row["created_at"]) if row.get("created_at") else None,
    )


@drafts_router.get("", response_model=list[CoachDraftOut])
def list_drafts(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    status: Annotated[DraftStatus, Query()] = "pending_review",
) -> list[CoachDraftOut]:
    client = service_client.client
    rows = rows_of(
        client.table("vendor_coach_drafts")
        .select("*")
        .eq("status", status)
        .order("created_at", desc=False)
        .limit(200)
        .execute()
    )
    names = _vendor_names(client, {str(r["vendor_id"]) for r in rows})
    return [_draft_out(row, names.get(str(row["vendor_id"]))) for row in rows]


@drafts_router.post("/{draft_id}/decision", response_model=CoachDraftOut)
def decide_draft(
    draft_id: UUID,
    body: DecisionBody,
    actor: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> CoachDraftOut:
    client = service_client.client
    _limit(client, actor.id)
    rows = rows_of(
        client.table("vendor_coach_drafts").select("*").eq("id", str(draft_id)).limit(1).execute()
    )
    if not rows:
        raise AppError(code="not_found", message="Coach draft not found", http_status=404)
    draft = rows[0]
    if str(draft.get("status")) != "pending_review":
        raise AppError(
            code="invalid_transition",
            message="Draft is not pending review",
            http_status=409,
        )

    reviewed_at = datetime.now(UTC).isoformat()
    if body.decision == "reject":
        patch = {
            "status": "rejected",
            "reviewed_at": reviewed_at,
            "reviewed_by": actor.id,
        }
        updated = rows_of(
            client.table("vendor_coach_drafts")
            .update(patch)
            .eq("id", str(draft_id))
            .execute()
        )[0]
        recorder.record(
            action="vendor_coach.reject",
            entity_type="vendor_coach_draft",
            entity_id=str(draft_id),
            before={"status": "pending_review"},
            after={"status": "rejected"},
        )
        names = _vendor_names(client, {str(updated["vendor_id"])})
        return _draft_out(updated, names.get(str(updated["vendor_id"])))

    patch: dict[str, Any] = {
        "status": "approved",
        "reviewed_at": reviewed_at,
        "reviewed_by": actor.id,
    }
    sent = False
    if _flag_send_enabled(client):
        profile_rows = rows_of(
            client.table("profiles")
            .select("id, phone, locale, notif_prefs")
            .eq("id", str(draft["owner_user_id"]))
            .limit(1)
            .execute()
        )
        profile = profile_rows[0] if profile_rows else {}
        sent = send_approved_coach_draft(service_client, draft=draft, profile=profile)
        if sent:
            patch["status"] = "sent"

    updated = rows_of(
        client.table("vendor_coach_drafts").update(patch).eq("id", str(draft_id)).execute()
    )[0]
    recorder.record(
        action="vendor_coach.approve",
        entity_type="vendor_coach_draft",
        entity_id=str(draft_id),
        before={"status": "pending_review"},
        after={"status": updated["status"], "sent": sent},
    )
    names = _vendor_names(client, {str(updated["vendor_id"])})
    return _draft_out(updated, names.get(str(updated["vendor_id"])))


admin_router.include_router(drafts_router)