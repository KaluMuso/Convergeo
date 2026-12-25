from __future__ import annotations

from typing import Annotated, Any

from app.core.internal_token import InternalTokenMisconfigured, resolve_internal_token, tokens_match
from app.deps import get_supabase_client
from app.errors import AppError
from app.services.notifications.adapter_registry import build_adapters
from app.services.notifications.dispatcher import run_dispatch_batch
from app.services.notifications.vendor_push import run_vendor_push_batch
from app.services.notifications.web_push import run_web_push_batch
from fastapi import APIRouter, Depends, Request

router = APIRouter(prefix="/internal/dispatch", tags=["internal-dispatch"])

_INTERNAL_TOKEN_ENV = "INTERNAL_DISPATCH_TOKEN"
_DEFAULT_INTERNAL_TOKEN = "dev-internal-dispatch"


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


async def require_internal_dispatch_token(request: Request) -> None:
    """Guard cron ticks — not publicly callable without the shared internal token."""
    expected = _expected_internal_token()
    provided = request.headers.get("X-Internal-Token")
    if not tokens_match(provided, expected):
        raise AppError(
            code="unauthorized",
            message="Invalid or missing internal dispatch token",
            http_status=401,
        )


def _build_adapters() -> dict[str, Any]:
    return build_adapters()


@router.post(
    "/tick",
    dependencies=[Depends(require_internal_dispatch_token)],
)
async def dispatch_tick(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, int]:
    stats = await run_dispatch_batch(supabase, _build_adapters())
    return {
        "processed": stats.processed,
        "sent": stats.sent,
        "failed": stats.failed,
        "skipped": stats.skipped,
        "retried": stats.retried,
    }


@router.post(
    "/web-push-tick",
    dependencies=[Depends(require_internal_dispatch_token)],
)
async def web_push_tick(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    """Send queued Web Push alerts (flag ``web_push``; fails closed without VAPID env)."""
    stats = await run_web_push_batch(supabase)
    return stats.as_dict()


@router.post(
    "/vendor-push-tick",
    dependencies=[Depends(require_internal_dispatch_token)],
)
async def vendor_push_tick(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    """Alert vendor phones about waiting orders (flag ``vendor_order_push``, off)."""
    stats = await run_vendor_push_batch(supabase)
    return stats.as_dict()
