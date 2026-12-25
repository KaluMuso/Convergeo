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
