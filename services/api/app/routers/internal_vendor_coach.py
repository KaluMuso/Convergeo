"""Weekly vendor coach tick (n8n → admin review drafts; flag ``vendor_coach``)."""

from __future__ import annotations

from typing import Annotated, Any

from app.deps import get_supabase_client
from app.routers.internal_n8n import require_internal_n8n_token
from app.services.vendor_coach.run import run_vendor_coach_tick
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

router = APIRouter(prefix="/internal/n8n/vendor-coach", tags=["internal-vendor-coach"])


class VendorCoachTickOut(BaseModel):
    enabled: bool
    period_key: str | None = None
    created: int = 0
    skipped: int = 0
    drafts: list[dict[str, Any]] = Field(default_factory=list)


@router.post(
    "/tick",
    response_model=VendorCoachTickOut,
    dependencies=[Depends(require_internal_n8n_token)],
)
async def vendor_coach_tick(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> VendorCoachTickOut:
    result = await run_vendor_coach_tick(supabase)
    return VendorCoachTickOut(**result)