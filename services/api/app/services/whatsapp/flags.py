"""Feature flags for the vendor WhatsApp lane. Missing or unreadable means off."""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

WA_JOIN_INFO = "wa_join_info"
WA_JOIN_FORM = "wa_join_form"
WA_VENDOR_MENU = "wa_vendor_menu"
WA_VENDOR_ADD_PRODUCT = "wa_vendor_add_product"
WA_VENDOR_SHOP = "wa_vendor_shop"
WA_VENDOR_STOCK = "wa_vendor_stock"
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
