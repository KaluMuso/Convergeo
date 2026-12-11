from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

LUSAKA = ZoneInfo("Africa/Lusaka")


def lusaka_period_key(*, now: datetime | None = None) -> str:
    """ISO week label in Africa/Lusaka (one coach draft per vendor per week)."""
    instant = now or datetime.now(UTC)
    iso = instant.astimezone(LUSAKA).isocalendar()
    return f"{iso.year}W{iso.week:02d}"