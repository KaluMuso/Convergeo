"""Feature flag ``classifieds_live`` — fail closed."""

from __future__ import annotations

from typing import Any, Protocol

from app.errors import AppError
from app.services.coupons.store import flag_enabled

FLAG = "classifieds_live"


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


def classifieds_live(service_client: ServiceRoleClient) -> bool:
    return flag_enabled(service_client, FLAG)


def require_classifieds_live(service_client: ServiceRoleClient) -> None:
    if not classifieds_live(service_client):
        raise AppError(
            code="pilot.coming_soon",
            message="Classifieds are not available yet",
            http_status=404,
            details={"flag": FLAG, "message_key": "classifieds.errors.disabled"},
        )