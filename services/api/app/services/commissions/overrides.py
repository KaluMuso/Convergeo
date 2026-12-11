"""Per-vendor commission overrides (founding-vendor offer).

Resolution order at order time: an active override (``starts_at <= now < ends_at``, not
revoked) wins; otherwise the normal category rate applies. The resolved rate is written into
``orders.commission_snapshot``, so expiry or revocation never changes an order already placed.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger(__name__)

TABLE = "vendor_commission_overrides"
OVERRIDE_KIND = "vendor_override"


def _parse_ts(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def is_active(row: dict[str, Any], *, now: datetime) -> bool:
    if row.get("revoked_at") is not None:
        return False
    starts = _parse_ts(row.get("starts_at"))
    ends = _parse_ts(row.get("ends_at"))
    if starts is None or ends is None:
        return False
    return starts <= now < ends


def resolve_active_overrides(
    rows: Iterable[dict[str, Any]], *, now: datetime
) -> dict[str, tuple[int, str | None]]:
    """vendor_id -> (rate_bps, override_id) for rows active at ``now``.

    The DB forbids overlapping rows; if data ever disagrees, the lowest rate wins so the
    result is deterministic.
    """
    best: dict[str, tuple[int, str | None]] = {}
    for row in rows:
        vendor_id = row.get("vendor_id")
        bps = row.get("rate_bps")
        if not isinstance(vendor_id, str) or isinstance(bps, bool) or not isinstance(bps, int):
            continue
        if bps < 0 or not is_active(row, now=now):
            continue
        override_id = row.get("id") if isinstance(row.get("id"), str) else None
        current = best.get(vendor_id)
        if current is None or bps < current[0]:
            best[vendor_id] = (bps, override_id)
    return best


def load_active_overrides(
    client: Any, vendor_ids: list[str], *, now: datetime | None = None
) -> dict[str, tuple[int, str | None]]:
    """Active overrides for the given vendors. Any read failure falls back to no override
    (the normal category rate), logged loudly — checkout must never break on this lookup."""
    if not vendor_ids:
        return {}
    moment = now or datetime.now(UTC)
    try:
        response = (
            client.table(TABLE)
            .select("id, vendor_id, rate_bps, starts_at, ends_at, revoked_at")
            .in_("vendor_id", vendor_ids)
            .execute()
        )
    except Exception:
        logger.exception("vendor commission override lookup failed; using category rates")
        return {}
    rows = response.data if isinstance(response.data, list) else []
    return resolve_active_overrides([r for r in rows if isinstance(r, dict)], now=moment)
