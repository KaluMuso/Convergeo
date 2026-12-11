"""Internal cron: expire stale appointment slot requests (4h TTL)."""

from __future__ import annotations

from typing import Annotated

from app.core.internal_token import InternalTokenMisconfigured, resolve_internal_token, tokens_match
from app.errors import AppError
from app.schemas.base import StrictModel
from app.services.booking.store import expire_stale_booking_requests
from fastapi import APIRouter, Depends, Request
from pydantic import Field

router = APIRouter(prefix="/internal/service-bookings", tags=["internal-service-bookings"])

_INTERNAL_TOKEN_ENV = "INTERNAL_SERVICE_BOOKINGS_TOKEN"
_DEFAULT_INTERNAL_TOKEN = "dev-internal-service-bookings"


class ExpireTickRequest(StrictModel):
    limit: int = Field(default=50, ge=1, le=200)


class ExpireTickResponse(StrictModel):
    expired: int


def _expected_token() -> str:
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


async def require_internal_service_bookings_token(request: Request) -> None:
    expected = _expected_token()
    provided = request.headers.get("X-Internal-Token")
    if not tokens_match(provided, expected):
        raise AppError(
            code="unauthorized",
            message="Invalid or missing internal service-bookings token",
            http_status=401,
        )


@router.post(
    "/expire-tick",
    response_model=ExpireTickResponse,
    dependencies=[Depends(require_internal_service_bookings_token)],
)
async def expire_booking_requests_tick(
    body: ExpireTickRequest | None = None,
) -> ExpireTickResponse:
    req = body or ExpireTickRequest()
    count = expire_stale_booking_requests(limit=req.limit)
    return ExpireTickResponse(expired=count)