"""Admin: estimated cost per use of every AI listing-media feature, plus flag state."""

from __future__ import annotations

from typing import Annotated, Any

from app.core.auth import CurrentUser, require_role
from app.deps import get_supabase_client
from app.schemas.base import StrictModel
from app.services.ai_media import costs, flags
from app.services.kyc.state_machine import ServiceRoleClient
from fastapi import APIRouter, Depends

router = APIRouter(prefix="/admin/ai-media", tags=["admin-ai-media"])


class CostsResponse(StrictModel):
    costs: list[dict[str, Any]]
    flags: dict[str, bool]


@router.get("/costs", response_model=CostsResponse)
async def ai_media_costs(
    _admin: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> CostsResponse:
    return CostsResponse(
        costs=costs.cost_table(), flags=flags.enabled_features(service_client.client)
    )
