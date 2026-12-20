"""WhatsApp order updates to the checkout contact phone (pilot fallback, default OFF).

A buyer who signed up with email has no SMS-confirmed ``profiles.phone``, so order WhatsApp
messages had nowhere to go. While ``feature_flags.whatsapp_checkout_phone_fallback`` is ON,
the dispatcher may use the number the buyer typed at checkout (``checkout_groups.contact_phone``)
for a short list of order-status utility templates only. A confirmed profile phone always wins.

Limits (King, 20 Dec 2026): order-status templates only, no marketing, nothing beyond the order
reference and amount, and the checkout review step shows the number so a typo can be fixed.
"""

from __future__ import annotations

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

FALLBACK_FLAG = "whatsapp_checkout_phone_fallback"

#: Utility templates whose variables are only the order reference, amount and a link. Shipping
#: and pickup templates carry addresses, riders or pickup codes, so they are not on this list.
FALLBACK_TEMPLATES = frozenset(
    {
        "order_confirmed",
        "payment_received",
        "order_delivered",
        "order_completed",
        "order_cancelled",
    }
)

_ZM_MOBILE = re.compile(r"^\+260(7|9)\d{8}$")


def fallback_flag_enabled(client: Any) -> bool:
    """Fail closed: a missing row or a read error means OFF."""
    try:
        response = (
            client.table("feature_flags")
            .select("enabled")
            .eq("flag", FALLBACK_FLAG)
            .limit(1)
            .execute()
        )
    except Exception:
        logger.debug("checkout phone fallback flag read failed", exc_info=True)
        return False
    rows = getattr(response, "data", None)
    return bool(
        isinstance(rows, list)
        and rows
        and isinstance(rows[0], dict)
        and rows[0].get("enabled") is True
    )


def _row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        data = data[0] if data else None
    return data if isinstance(data, dict) else None


def lookup_checkout_contact_phone(
    client: Any, *, template: str | None, payload: dict[str, Any], user_id: str
) -> str | None:
    """The buyer's typed checkout phone for this order, or None when the fallback must not apply.

    Only for the allow-listed templates, only when the flag is ON, and only for an order that
    belongs to ``user_id``. The number must be a Zambian mobile in E.164.
    """
    if template not in FALLBACK_TEMPLATES or not user_id:
        return None
    order_id = payload.get("order_id")
    if not isinstance(order_id, str) or not order_id:
        return None
    if not fallback_flag_enabled(client):
        return None
    try:
        order = _row(
            client.table("orders")
            .select("checkout_group_id, customer_id")
            .eq("id", order_id)
            .maybe_single()
            .execute()
        )
        if not order or str(order.get("customer_id") or "") != user_id:
            return None
        group_id = order.get("checkout_group_id")
        if not isinstance(group_id, str) or not group_id:
            return None
        group = _row(
            client.table("checkout_groups")
            .select("contact_phone")
            .eq("id", group_id)
            .maybe_single()
            .execute()
        )
    except Exception:
        logger.debug("checkout contact phone lookup failed", exc_info=True)
        return None
    phone = (group or {}).get("contact_phone")
    if isinstance(phone, str) and _ZM_MOBILE.fullmatch(phone.strip()):
        return phone.strip()
    return None
