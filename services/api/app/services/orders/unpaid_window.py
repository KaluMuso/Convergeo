"""Pay-later window for unpaid prepaid orders (``platform_config.unpaid_order_window_minutes``).

Everything here applies only while the ``pay_later`` flag is on (absent or unreadable = off).
Then a failed, cancelled or unanswered Mobile Money attempt no longer drops the order: it stays
``placed`` ("Awaiting payment") holding its stock and coupon until ``created_at + window``.
The unpaid sweeper (``POST /internal/order-jobs/cancel-unpaid``) cancels it after that through
the guarded order transition; the reminder job warns the customer shortly before.

Pure helpers only (no I/O except the flag and config reads) so the router, the sweeper and the
customer order list agree on the same deadline.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Final

PAY_LATER_FLAG: Final = "pay_later"
WINDOW_KEY: Final = "unpaid_order_window_minutes"
DEFAULT_WINDOW_MINUTES: Final = 120
MIN_WINDOW_MINUTES: Final = 10
MAX_WINDOW_MINUTES: Final = 7 * 24 * 60
#: The in-app reminder goes out this long before the order would be auto-cancelled.
REMINDER_LEAD_MINUTES: Final = 30


def parse_window_minutes(raw: Any) -> int:
    """A config value as a valid window, or the default for anything missing/invalid."""
    value: int | None = None
    if isinstance(raw, bool):
        value = None
    elif isinstance(raw, int):
        value = raw
    elif isinstance(raw, str):
        text = raw.strip().strip('"')
        value = int(text) if text.isdigit() else None
    if value is None or not (MIN_WINDOW_MINUTES <= value <= MAX_WINDOW_MINUTES):
        return DEFAULT_WINDOW_MINUTES
    return value


def pay_later_on(client: Any) -> bool:
    """True only when the flag row says so; a missing row or any error means off."""
    try:
        response = (
            client.table("feature_flags")
            .select("enabled")
            .eq("flag", PAY_LATER_FLAG)
            .limit(1)
            .execute()
        )
        data = getattr(response, "data", None)
        row = data[0] if isinstance(data, list) and data else data
        return isinstance(row, dict) and row.get("enabled") is True
    except Exception:
        return False


def only_products(client: Any, order_ids: list[str]) -> bool:
    """True when every line is an ordinary product; any error or a missing id means no.

    Tickets and services are never paid later: their places are held for minutes, not hours,
    and they have their own checkout pages.
    """
    if not order_ids:
        return False
    try:
        response = (
            client.table("order_items").select("order_id, item_kind").in_("order_id", order_ids)
        ).execute()
        rows = getattr(response, "data", None)
        if not isinstance(rows, list):
            return False
        return {str(row["order_id"]) for row in rows} >= set(order_ids) and all(
            row["item_kind"] == "product" for row in rows
        )
    except Exception:
        return False


def pay_later_for_checkout(client: Any, checkout_group_id: str) -> bool:
    """True when this checkout's unpaid orders stay open for a later payment.

    A checkout is paid as a whole, so every order in it must still be ``placed``.
    """
    if not pay_later_on(client):
        return False
    try:
        response = (
            client.table("orders")
            .select("id, status")
            .eq("checkout_group_id", checkout_group_id)
            .execute()
        )
        rows = getattr(response, "data", None)
        if not isinstance(rows, list) or any(row["status"] != "placed" for row in rows):
            return False
        order_ids = [str(row["id"]) for row in rows]
    except Exception:
        return False
    return only_products(client, order_ids)


def load_window_minutes(client: Any) -> int:
    """Read the window through a Supabase table client; any error means the default."""
    try:
        response = (
            client.table("platform_config").select("value").eq("key", WINDOW_KEY).limit(1).execute()
        )
        data = getattr(response, "data", None)
        row = data[0] if isinstance(data, list) and data else data
        if isinstance(row, dict):
            return parse_window_minutes(row.get("value"))
    except Exception:
        pass
    return DEFAULT_WINDOW_MINUTES


def parse_timestamp(value: object) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def pay_by(created_at: object, window_minutes: int) -> datetime:
    return parse_timestamp(created_at) + timedelta(minutes=window_minutes)
