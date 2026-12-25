from __future__ import annotations

from typing import Annotated

from app.core.internal_token import InternalTokenMisconfigured, resolve_internal_token, tokens_match
from app.deps import get_supabase_client
from app.errors import AppError
from app.services.notifications.erase import clear_old_outbox_details
from app.services.privacy.export_purge import (
    ExportPurgeResult,
    ServiceRoleClient,
    run_export_purge,
)
from app.services.whatsapp_inbound import purge_old_inbound_messages
from fastapi import APIRouter, Depends, Request

router = APIRouter(prefix="/internal/privacy", tags=["internal-privacy"])

_INTERNAL_TOKEN_ENV = "INTERNAL_PRIVACY_TOKEN"
_DEFAULT_INTERNAL_TOKEN = "dev-internal-privacy"


def _expected_internal_token() -> str:
    try:
        return resolve_internal_token(
            _INTERNAL_TOKEN_ENV,
            dev_default=_DEFAULT_INTERNAL_TOKEN,
        )
    except InternalTokenMisconfigured as exc:
        raise AppError(
            code="configuration_error",
            message=str(exc),
            http_status=503,
        ) from exc


async def require_internal_privacy_token(request: Request) -> None:
    """Guard the export-purge tick — machine-to-machine, shared internal token only."""
    expected = _expected_internal_token()
    provided = request.headers.get("X-Internal-Token")
    if not tokens_match(provided, expected):
        raise AppError(
            code="unauthorized",
            message="Invalid or missing internal privacy token",
            http_status=401,
        )


@router.post(
    "/export-purge-tick",
    dependencies=[Depends(require_internal_privacy_token)],
)
async def export_purge_tick(
    service: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> dict[str, int]:
    """Delete account-data-export bundles older than the retention TTL (daily n8n tick)."""
    result: ExportPurgeResult = run_export_purge(service)
    return {"scanned": result.scanned, "deleted": result.deleted}


@router.post(
    "/whatsapp-inbound-purge-tick",
    dependencies=[Depends(require_internal_privacy_token)],
)
async def whatsapp_inbound_purge_tick(
    service: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> dict[str, int]:
    """Delete WhatsApp inbound messages older than 90 days (daily n8n tick)."""
    return {"deleted": purge_old_inbound_messages(service.client)}


@router.post(
    "/notification-purge-tick",
    dependencies=[Depends(require_internal_privacy_token)],
)
def notification_purge_tick(
    service: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> dict[str, int]:
    """Clear numbers, addresses and text from notifications older than 90 days (daily n8n tick).

    Not ``async``: it writes row by row and must not hold up other requests.
    """
    return {"cleared": clear_old_outbox_details(service.client)}
