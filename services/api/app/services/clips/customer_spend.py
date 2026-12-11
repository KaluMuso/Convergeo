"""M17 customer clips — monthly cost guard (separate from vendor ``clip_spend_monthly``)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Final, Protocol

from app.errors import AppError
from app.services.clips import spend as vendor_spend

logger = logging.getLogger(__name__)

SPEND_TABLE: Final = "customer_clip_spend_monthly"
CONFIG_TABLE: Final = "platform_config"
CAP_KEY: Final = "clip_customer_monthly_cap_usd"
DEFAULT_MONTHLY_CAP_USD: Final = 3
MICROS_PER_USD: Final = 1_000_000


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def monthly_cap_usd_micros(service_client: ServiceRoleClient) -> int:
    try:
        rows = _rows(
            service_client.client.table(CONFIG_TABLE)
            .select("value")
            .eq("key", CAP_KEY)
            .maybe_single()
            .execute()
        )
        raw = rows[0].get("value") if rows else None
    except Exception:
        logger.warning("customer clip cap config read failed; using default")
        raw = None
    cap_usd = DEFAULT_MONTHLY_CAP_USD
    if isinstance(raw, bool):
        pass
    elif isinstance(raw, (int, float)):
        cap_usd = int(raw)
    elif isinstance(raw, str) and raw.strip().isdigit():
        cap_usd = int(raw.strip())
    return max(0, cap_usd) * MICROS_PER_USD


def _month_row(service_client: ServiceRoleClient, month_key: str) -> dict[str, Any] | None:
    rows = _rows(
        service_client.client.table(SPEND_TABLE)
        .select("month_key, total_usd_micros, killed_at, admin_reset_at")
        .eq("month_key", month_key)
        .maybe_single()
        .execute()
    )
    return rows[0] if rows else None


def current_month_key(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).strftime("%Y-%m")


def is_killed(service_client: ServiceRoleClient, *, month_key: str | None = None) -> bool:
    row = _month_row(service_client, month_key or current_month_key())
    if not row:
        return False
    killed_at = row.get("killed_at")
    if not killed_at:
        return False
    reset_at = row.get("admin_reset_at")
    if reset_at and str(reset_at) >= str(killed_at):
        return False
    return True


def record_spend(
    service_client: ServiceRoleClient,
    *,
    usd_micros: int,
    clips: int = 0,
    bytes_served: int = 0,
    month_key: str | None = None,
) -> int:
    key = month_key or current_month_key()
    response = service_client.client.rpc(
        "customer_clip_record_spend",
        {
            "p_month_key": key,
            "p_usd_micros": max(0, int(usd_micros)),
            "p_clips": max(0, int(clips)),
            "p_bytes": max(0, int(bytes_served)),
            "p_cap_usd_micros": monthly_cap_usd_micros(service_client),
        },
    ).execute()
    data = getattr(response, "data", None)
    if isinstance(data, int):
        return data
    if isinstance(data, list) and data and isinstance(data[0], int):
        return data[0]
    return 0


def raise_if_killed(service_client: ServiceRoleClient) -> None:
    try:
        killed = is_killed(service_client)
    except Exception:
        logger.warning("customer clip spend guard unreadable; refusing upload")
        killed = True
    if killed:
        raise AppError(
            code="customer_clip_cost_kill_switch",
            message="Customer clip uploads are paused for this month",
            http_status=503,
            details={
                "i18n_key": "customerClips.cost.paused",
                "message_key": "customerClips.cost.paused",
            },
        )


def transcode_cost_micros(service_client: ServiceRoleClient, *, clips: int = 1) -> int:
    """Reuse vendor unit rates; accounting lands in a separate table."""
    return vendor_spend.transcode_cost_micros(service_client, clips=clips)


def _usd_to_micros(usd: Decimal) -> int:
    return int((usd * Decimal(MICROS_PER_USD)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))