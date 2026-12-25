"""Feature flags for the WhatsApp lanes. Missing or unreadable means off."""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

WHATSAPP_ENGINE = "whatsapp_engine"
WA_VENDOR_MENU = "wa_vendor_menu"
WA_VENDOR_ADD_PRODUCT = "wa_vendor_add_product"
WA_VENDOR_SHOP = "wa_vendor_shop"
WA_VENDOR_STOCK = "wa_vendor_stock"
# Which menus are on. A role whose flag is off is treated as an unknown number.
PERSONA_FLAGS = {
    "admin": "wa_persona_admin",
    "vendor": "wa_persona_vendor",
    "courier": "wa_persona_courier",
    "customer": "wa_persona_customer",
    "unknown": "wa_persona_unknown",
}
VENDOR_FLAGS = (WA_VENDOR_MENU, WA_VENDOR_ADD_PRODUCT, WA_VENDOR_SHOP, WA_VENDOR_STOCK)


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def flag_enabled(client: Any, flag: str) -> bool:
    """True only when ``feature_flags.enabled`` is exactly true. Fails closed."""
    try:
        response = (
            client.table("feature_flags").select("enabled").eq("flag", flag).limit(1).execute()
        )
    except Exception as exc:
        logger.warning(
            "whatsapp.flag_read_failed",
            extra={"flag": flag, "error_type": type(exc).__name__},
        )
        return False
    rows = _rows(response)
    return bool(rows) and rows[0].get("enabled") is True


def flags_on(client: Any, flags: tuple[str, ...]) -> frozenset[str]:
    """The flags among these that are on, in one read. Fails closed."""
    try:
        response = (
            client.table("feature_flags").select("flag, enabled").in_("flag", list(flags)).execute()
        )
    except Exception as exc:
        logger.warning("whatsapp.flags_read_failed error_type=%s", type(exc).__name__)
        return frozenset()
    return frozenset(str(row.get("flag")) for row in _rows(response) if row.get("enabled") is True)
