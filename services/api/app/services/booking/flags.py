"""Kill switch for live slot booking (``booking_slots_live``, default OFF)."""

from __future__ import annotations

import logging
from typing import Any, Protocol

from app.errors import AppError

logger = logging.getLogger(__name__)

BOOKING_SLOTS_FLAG = "booking_slots_live"


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


def booking_slots_live(service_client: ServiceRoleClient) -> bool:
    """Read fresh on every call. Missing row or read error => OFF (fail closed)."""
    try:
        response = (
            service_client.client.table("feature_flags")
            .select("enabled")
            .eq("flag", BOOKING_SLOTS_FLAG)
            .maybe_single()
            .execute()
        )
    except Exception:
        logger.warning("booking_slots_live flag read failed; treating as disabled")
        return False
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return bool(data.get("enabled", False))
    return False


def require_booking_slots_live(service_client: ServiceRoleClient) -> None:
    if not booking_slots_live(service_client):
        raise AppError(
            code="feature_disabled",
            message="Appointment slot booking is not available yet",
            http_status=404,
            details={"message_key": "services.slotBooking.errors.disabled"},
        )