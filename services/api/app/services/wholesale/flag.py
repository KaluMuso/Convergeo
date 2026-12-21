"""Feature flag ``wholesale_buyer`` — fail CLOSED.

OFF (or a missing row, or any read error) keeps the founder rule that wholesale
and tier prices are vendor-app only: no supplies page, retail-only cart/checkout.
"""

from __future__ import annotations

from typing import Any, Final, Protocol

from app.errors import AppError

FLAG: Final = "wholesale_buyer"


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


def wholesale_buyer_enabled(service_client: ServiceRoleClient) -> bool:
    try:
        response = (
            service_client.client.table("feature_flags")
            .select("enabled")
            .eq("flag", FLAG)
            .maybe_single()
            .execute()
        )
        data = getattr(response, "data", None)
        if isinstance(data, dict):
            return data.get("enabled") is True
    except Exception:
        return False
    return False


def require_wholesale_buyer_enabled(service_client: ServiceRoleClient) -> None:
    if not wholesale_buyer_enabled(service_client):
        raise AppError(
            code="feature_disabled",
            message="Supplies is not available",
            http_status=404,
            details={"message_key": "common.featureUnavailable"},
        )
