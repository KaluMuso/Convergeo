"""Admin text AI assist for listings, with optional web lookup (sources stored).

Same rules as the vendor surface (proposal only, no prices, no photos, review
before accept) plus ``web_lookup`` which is admin-only at launch.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
from app.core.auth import CurrentUser, require_role
from app.deps import get_supabase_client
from app.routers.admin_base import router as admin_router
from app.routers.vendor_ai_assist import (
    DecisionRequest,
    OkResponse,
    SuggestRequest,
    SuggestResponse,
)
from app.services.admin_category_ai.guard import reset_text_kill
from app.services.listing_ai_assist import service
from fastapi import APIRouter, Depends
from pydantic import Field

ai_assist_router = APIRouter(prefix="/ai-assist", tags=["admin-ai-assist"])


class AdminSuggestRequest(SuggestRequest):
    web_lookup: bool = Field(default=False)


@ai_assist_router.post("/suggest", response_model=SuggestResponse)
async def admin_suggest(
    body: AdminSuggestRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> SuggestResponse:
    result = await service.run_suggestion(
        service_client.client,
        role="admin",
        actor_id=current_user.id,
        vendor_id=None,
        kind=body.kind,
        name=body.name.strip(),
        brand=body.brand,
        category_name=body.category_name,
        web_lookup=body.web_lookup,
    )
    return SuggestResponse(**result)


@ai_assist_router.post("/suggestions/{suggestion_id}/decision", response_model=OkResponse)
async def admin_decision(
    suggestion_id: UUID,
    body: DecisionRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> OkResponse:
    service.record_decision(
        service_client.client,
        suggestion_id=str(suggestion_id),
        actor_id=current_user.id,
        decision=body.decision,
    )
    return OkResponse()


class ResetResponse(OkResponse):
    reset: bool


@ai_assist_router.post("/reset-text-kill", response_model=ResetResponse)
async def admin_reset_text_kill(
    _: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[Any, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> ResetResponse:
    """Clear the text kill switch (it also clears itself at month rollover). Audited."""
    reset = reset_text_kill(service_client.client)
    recorder.record(
        action="ai_assist.text_kill.reset",
        entity_type="ai_assist_spend_monthly",
        entity_id=None,
        before={"killed": True},
        after={"reset": reset},
    )
    return ResetResponse(reset=reset)


admin_router.include_router(ai_assist_router)
