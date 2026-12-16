"""Feature flag, daily quotas, monthly spend ceiling for admin category AI."""

from __future__ import annotations

import importlib
import logging
import threading
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal
from zoneinfo import ZoneInfo

from app.core.ratelimit import bump_rate_counter
from app.errors import AppError

logger = logging.getLogger(__name__)

FLAG = "admin_ai_assist"
CONFIG_TABLE = "platform_config"
SPEND_TABLE = "admin_ai_spend_monthly"
TEXT_SPEND_TABLE = "ai_assist_spend_monthly"
MICROS_PER_USD = 1_000_000
DEFAULT_MONTHLY_CAP_USD = 3
DEFAULT_IMAGE_DAILY = 5
DEFAULT_TEXT_MONTHLY_CAP_USD = 10
DEFAULT_VENDOR_TEXT_DAILY = 20
DEFAULT_TEXT_DAILY = 100
DEFAULT_IMAGE_UNIT_USD = Decimal("0.04")
DEFAULT_TEXT_RATE_PER_M = Decimal("0.15")
LUZAKA = ZoneInfo("Africa/Harare")

_config_cache: dict[str, tuple[float, Any]] = {}
_config_lock = threading.Lock()
_CONFIG_TTL = 60.0

QuotaKind = Literal["image", "text"]


def _service_client() -> Any:
    return importlib.import_module("app.supabase_client").get_supabase_service_client().client


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    return data if isinstance(data, dict) else None


def clear_admin_ai_config_cache() -> None:
    with _config_lock:
        _config_cache.clear()


def _read_config(client: Any, key: str) -> Any | None:
    now = datetime.now(UTC).timestamp()
    with _config_lock:
        cached = _config_cache.get(key)
        if cached and cached[0] > now:
            return cached[1]
    try:
        row = _single_row(
            client.table(CONFIG_TABLE).select("value").eq("key", key).maybe_single().execute()
        )
        parsed = row.get("value") if row else None
    except Exception:
        logger.warning("Failed reading platform_config %s", key, exc_info=True)
        parsed = None
    with _config_lock:
        _config_cache[key] = (now + _CONFIG_TTL, parsed)
    return parsed


def _int_config(raw: Any, default: int) -> int:
    if isinstance(raw, int) and raw > 0:
        return raw
    if isinstance(raw, str) and raw.isdigit():
        return max(int(raw), 1)
    return default


def is_admin_ai_enabled(client: Any | None = None) -> bool:
    service = client or _service_client()
    try:
        row = _single_row(
            service.table("feature_flags")
            .select("enabled")
            .eq("flag", FLAG)
            .maybe_single()
            .execute()
        )
    except Exception:
        return False
    return bool(row and row.get("enabled"))


def assert_admin_ai_enabled(client: Any | None = None) -> None:
    if not is_admin_ai_enabled(client):
        raise AppError(
            code="admin_ai.disabled",
            message="admin.config.categories.ai.disabled",
            http_status=404,
            details={"i18n_key": "admin.config.categories.ai.disabled"},
        )


def current_month_key(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).strftime("%Y-%m")


def lusaka_day_key(now: datetime | None = None) -> str:
    instant = now or datetime.now(UTC)
    return instant.astimezone(LUZAKA).strftime("%Y-%m-%d")


def _spend_table(kind: QuotaKind) -> str:
    return TEXT_SPEND_TABLE if kind == "text" else SPEND_TABLE


def monthly_cap_usd_micros(client: Any | None = None, kind: QuotaKind = "image") -> int:
    """Images share the $3 cap; text has its own budget (default $10)."""
    service = client or _service_client()
    if kind == "text":
        raw = _read_config(service, "ai_assist_monthly_text_cap_usd")
        return _int_config(raw, DEFAULT_TEXT_MONTHLY_CAP_USD) * MICROS_PER_USD
    raw = _read_config(service, "admin_ai_monthly_cap_usd")
    return _int_config(raw, DEFAULT_MONTHLY_CAP_USD) * MICROS_PER_USD


def _month_row(client: Any, month_key: str, kind: QuotaKind = "image") -> dict[str, Any] | None:
    return _single_row(
        client.table(_spend_table(kind))
        .select("month_key,total_usd_micros,killed_at,admin_reset_at")
        .eq("month_key", month_key)
        .maybe_single()
        .execute()
    )


def is_monthly_killed(
    client: Any | None = None,
    month_key: str | None = None,
    kind: QuotaKind = "image",
) -> bool:
    service = client or _service_client()
    key = month_key or current_month_key()
    row = _month_row(service, key, kind)
    if not row or not row.get("killed_at"):
        return False
    reset_at = row.get("admin_reset_at")
    if reset_at and str(reset_at) >= str(row["killed_at"]):
        return False
    return True


def combined_month_spend_micros(client: Any | None = None) -> int:
    """Image + text assist spend plus Ask Vergeo spend for the current month."""
    service = client or _service_client()
    key = current_month_key()
    total = 0
    for kind in ("image", "text"):
        row = _month_row(service, key, kind)
        total += int(row.get("total_usd_micros") or 0) if row else 0
    from app.services.ask import spend as ask_spend

    total += ask_spend.current_month_total_usd_micros(client=service, month_key=key)
    return total


def raise_if_monthly_killed(client: Any | None = None, kind: QuotaKind = "image") -> None:
    if is_monthly_killed(client, kind=kind):
        raise AppError(
            code="admin_ai.monthly_cap",
            message="admin.config.categories.ai.monthlyCap",
            http_status=503,
            details={"i18n_key": "admin.config.categories.ai.monthlyCap"},
        )
    # Overall ceiling (the Ask Vergeo $15 kill-switch figure) across image + text + Ask.
    # Read-only here: Ask itself is never blocked by assist spend.
    from app.services.ask import spend as ask_spend

    if combined_month_spend_micros(client) >= ask_spend.monthly_cap_usd_micros(client):
        raise AppError(
            code="admin_ai.monthly_cap",
            message="admin.config.categories.ai.monthlyCap",
            http_status=503,
            details={"i18n_key": "admin.config.categories.ai.monthlyCap"},
        )


def daily_limit(client: Any | None = None, kind: QuotaKind = "text") -> int:
    service = client or _service_client()
    key = "admin_ai_daily_image_quota" if kind == "image" else "admin_ai_daily_text_quota"
    default = DEFAULT_IMAGE_DAILY if kind == "image" else DEFAULT_TEXT_DAILY
    return _int_config(_read_config(service, key), default)


def consume_vendor_text_quota(*, client: Any | None = None, vendor_id: str) -> None:
    """Per-vendor daily text calls (default 20) so one vendor cannot drain the budget."""
    service = client or _service_client()
    limit = _int_config(
        _read_config(service, "ai_assist_vendor_daily_text_quota"), DEFAULT_VENDOR_TEXT_DAILY
    )
    allowed, _retry = bump_rate_counter(
        scope="ai_assist_vendor_text",
        key=f"vendor:{vendor_id}:{lusaka_day_key()}",
        window=timedelta(hours=26),
        limit=limit,
        client=service,
    )
    if not allowed:
        raise AppError(
            code="ai_assist.vendor_daily_cap",
            message="aiAssist.vendorDailyCap",
            http_status=429,
            details={"i18n_key": "aiAssist.vendorDailyCap", "limit": limit},
        )


def consume_daily_quota(
    *, client: Any | None = None, kind: QuotaKind, units_per_request: int = 1
) -> None:
    """Bump platform-wide daily counter; raises when cap is hit.

    The configured quota counts items (images), so a request that makes
    ``units_per_request`` items is allowed ``quota // units_per_request`` times a day
    (at least once).
    """
    service = client or _service_client()
    limit = max(daily_limit(client=service, kind=kind) // max(units_per_request, 1), 1)
    scope = f"admin_ai_{kind}"
    key = f"platform:{lusaka_day_key()}"
    allowed, _retry = bump_rate_counter(
        scope=scope,
        key=key,
        window=timedelta(hours=26),
        limit=limit,
        client=service,
    )
    if not allowed:
        raise AppError(
            code="admin_ai.daily_cap",
            message="admin.config.categories.ai.dailyCap",
            http_status=429,
            details={"i18n_key": "admin.config.categories.ai.dailyCap", "kind": kind},
        )


def estimate_cost_micros(
    *,
    kind: QuotaKind,
    units: int,
    model: str | None,
    client: Any | None = None,
) -> int:
    if units <= 0:
        return 0
    if kind == "image":
        usd = DEFAULT_IMAGE_UNIT_USD
    else:
        service = client or _service_client()
        raw = _read_config(service, "admin_ai_model_rates")
        rate = DEFAULT_TEXT_RATE_PER_M
        if isinstance(raw, dict):
            try:
                rate = Decimal(str(raw.get(model or "default", raw.get("default", rate))))
            except Exception:
                pass
        usd = (Decimal(units) * rate) / Decimal(1_000_000)
    micros = (usd * Decimal(MICROS_PER_USD)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(micros)


def record_admin_ai_spend(
    *,
    client: Any | None = None,
    micros: int,
    month_key: str | None = None,
    kind: QuotaKind = "image",
) -> None:
    if micros <= 0:
        return
    service = client or _service_client()
    key = month_key or current_month_key()
    cap = monthly_cap_usd_micros(service, kind)
    if kind == "text":
        # Atomic add + kill-switch trip in one SQL statement (no lost updates).
        service.rpc(
            "ai_assist_add_text_spend",
            {"p_month_key": key, "p_micros": micros, "p_cap": cap},
        ).execute()
        return
    row = _month_row(service, key, kind)
    total = int(row.get("total_usd_micros") or 0) if row else 0
    total += micros
    payload = {
        "month_key": key,
        "total_usd_micros": total,
        "updated_at": datetime.now(UTC).isoformat(),
    }
    if total >= cap and not (row and row.get("killed_at")):
        payload["killed_at"] = datetime.now(UTC).isoformat()
    service.table(_spend_table(kind)).upsert(payload, on_conflict="month_key").execute()


def reset_text_kill(client: Any | None = None, month_key: str | None = None) -> bool:
    """Admin reset of the text kill switch (month rollover also clears it)."""
    service = client or _service_client()
    params = {"p_month_key": month_key} if month_key else {}
    data = getattr(service.rpc("ai_assist_reset_text_kill", params).execute(), "data", None)
    return bool(data)
