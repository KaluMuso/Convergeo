"""Persist admin-only AI review flags (never mutates listings or prices)."""

from __future__ import annotations

import logging
from typing import Any, Literal

logger = logging.getLogger(__name__)

TABLE = "ai_listing_review_flags"
FlagKind = Literal[
    "duplicate_hint",
    "photo_mismatch",
    "price_anomaly",
    "fake_compare_at",
    "banned_keyword",
]
FlagStatus = Literal["open", "dismissed", "actioned"]


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return [data] if isinstance(data, dict) else []


def insert_flag(
    client: Any,
    *,
    flag_kind: FlagKind,
    summary: str,
    detail: dict[str, Any],
    vendor_id: str | None = None,
    product_id: str | None = None,
    listing_id: str | None = None,
) -> dict[str, Any] | None:
    """Best-effort insert; failures are logged and ignored."""
    try:
        inserted = _rows(
            client.table(TABLE)
            .insert(
                {
                    "flag_kind": flag_kind,
                    "summary": summary[:500],
                    "detail": detail,
                    "vendor_id": vendor_id,
                    "product_id": product_id,
                    "listing_id": listing_id,
                    "status": "open",
                }
            )
            .execute()
        )
        return inserted[0] if inserted else None
    except Exception:
        logger.warning(
            "Failed to insert ai_listing_review_flag kind=%s listing=%s",
            flag_kind,
            listing_id,
            exc_info=True,
        )
        return None


def list_flags(
    client: Any,
    *,
    status: FlagStatus = "open",
    limit: int = 50,
) -> list[dict[str, Any]]:
    response = (
        client.table(TABLE)
        .select(
            "id,flag_kind,status,vendor_id,product_id,listing_id,summary,detail,created_at,updated_at"
        )
        .eq("status", status)
        .order("created_at", desc=True)
        .limit(max(1, min(limit, 100)))
        .execute()
    )
    return _rows(response)


def update_flag_status(
    client: Any,
    *,
    flag_id: str,
    status: FlagStatus,
    reviewed_by: str,
) -> dict[str, Any] | None:
    from datetime import UTC, datetime

    response = (
        client.table(TABLE)
        .update(
            {
                "status": status,
                "reviewed_by": reviewed_by,
                "reviewed_at": datetime.now(UTC).isoformat(),
            }
        )
        .eq("id", flag_id)
        .eq("status", "open")
        .execute()
    )
    rows = _rows(response)
    return rows[0] if rows else None