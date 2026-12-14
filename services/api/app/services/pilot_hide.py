"""Pilot hide feature flags — fail OPEN for these seven only.

Seeded ``enabled=true`` so prod behaviour is unchanged until King flips a flag OFF
in admin. For these flags only: a missing row or a read error is treated as ENABLED
(logged) so existing deployments never lose a live feature silently.

Other feature flags (coupons, social_contacts, clips, …) keep their own semantics.
"""

from __future__ import annotations

import logging
from typing import Any, Final, Protocol

from app.errors import AppError

logger = logging.getLogger(__name__)

WISHLIST_FLAG: Final = "wishlist"
VENDOR_IMPORTS_FLAG: Final = "vendor_imports"
BUSINESS_BUYERS_FLAG: Final = "business_buyers"
VENDOR_COLLECTIONS_FLAG: Final = "vendor_collections"
VENDOR_BULK_PRICE_FLAG: Final = "vendor_bulk_price"
ADS_FLASH_DEALS_FLAG: Final = "ads_flash_deals"
ASK_VERGEO_FLAG: Final = "ask_vergeo"

PILOT_HIDE_FLAGS: Final = (
    WISHLIST_FLAG,
    VENDOR_IMPORTS_FLAG,
    BUSINESS_BUYERS_FLAG,
    VENDOR_COLLECTIONS_FLAG,
    VENDOR_BULK_PRICE_FLAG,
    ADS_FLASH_DEALS_FLAG,
    ASK_VERGEO_FLAG,
)

FEATURE_UNAVAILABLE_KEY = "common.featureUnavailable"


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


def pilot_hide_enabled(service_client: ServiceRoleClient, flag: str) -> bool:
    """Return False only when the row exists and ``enabled`` is false."""
    if flag not in PILOT_HIDE_FLAGS:
        logger.warning("pilot_hide_unknown_flag", extra={"flag": flag})
        return True
    try:
        response = (
            service_client.client.table("feature_flags")
            .select("enabled")
            .eq("flag", flag)
            .maybe_single()
            .execute()
        )
    except Exception:
        logger.warning(
            "pilot_hide_flag_read_failed_default_on",
            extra={"flag": flag},
            exc_info=True,
        )
        return True
    data = getattr(response, "data", None)
    if data is None:
        logger.info("pilot_hide_flag_row_missing_default_on", extra={"flag": flag})
        return True
    if isinstance(data, list):
        data = data[0] if data else None
    if not isinstance(data, dict):
        return True
    return bool(data.get("enabled", False))


def require_pilot_hide(service_client: ServiceRoleClient, flag: str) -> None:
    if pilot_hide_enabled(service_client, flag):
        return
    raise AppError(
        code="feature_disabled",
        message="This feature is not available",
        http_status=404,
        details={"flag": flag, "message_key": FEATURE_UNAVAILABLE_KEY},
    )


def pilot_hide_public_config(service_client: ServiceRoleClient) -> dict[str, bool]:
    return {name: pilot_hide_enabled(service_client, name) for name in PILOT_HIDE_FLAGS}