"""Admin classified listing moderation (restore after report auto-hide)."""

from __future__ import annotations

from typing import Annotated, Any, Protocol

from app.core.auth import CurrentUser, get_current_user, require_role
from app.deps import get_supabase_client
from app.routers.admin_base import router as admin_router
from app.schemas.base import StrictModel
from app.services.classifieds.errors import map_classifieds_rpc_error
from fastapi import APIRouter, Depends
from postgrest.exceptions import APIError
from pydantic import Field

classifieds_router = APIRouter(prefix="/classifieds", tags=["admin-classifieds"])


class RestoreRequest(StrictModel):
    reason: str = Field(min_length=3, max_length=500)


class RestoreResponse(StrictModel):
    status: str


class _ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


@classifieds_router.post("/{listing_id}/restore", response_model=RestoreResponse)
async def restore_classified_listing(
    listing_id: str,
    body: RestoreRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> RestoreResponse:
    try:
        service_client.client.rpc(
            "classified_transition_listing",
            {"p_listing_id": listing_id, "p_to": "live", "p_actor": current_user.id},
        ).execute()
    except APIError as exc:
        raise map_classifieds_rpc_error(exc) from exc
    service_client.client.table("audit_log").insert(
        {
            "actor": current_user.id,
            "action": "classified_listing.admin_restore",
            "entity_type": "classified_listing",
            "entity_id": listing_id,
            "after": {"reason": body.reason},
        }
    ).execute()
    return RestoreResponse(status="live")


admin_router.include_router(classifieds_router)