"""Persist and compute RFQ quote expiry without mutating on read paths."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any


def _parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def quote_effective_status(row: dict[str, Any], *, now: datetime | None = None) -> str:
    """Return stored status, or ``expired`` when a submitted quote is past ``expires_at``."""
    status = str(row.get("status", ""))
    if status != "submitted":
        return status
    expires_at = _parse_timestamp(str(row["expires_at"]) if row.get("expires_at") else None)
    instant = now or datetime.now(tz=UTC)
    if expires_at is not None and expires_at <= instant:
        return "expired"
    return status


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


def persist_expired_submitted_quotes(
    client: Any,
    *,
    job_id: str | None = None,
    limit: int = 200,
    cursor: str | None = None,
    now: datetime | None = None,
) -> tuple[int, str | None]:
    """Mark eligible submitted quotes as expired. Returns (updated_count, next_cursor)."""
    instant = now or datetime.now(tz=UTC)
    query = (
        client.table("job_quotes")
        .select("id, expires_at, status")
        .eq("status", "submitted")
        .lte("expires_at", instant.isoformat())
        .order("id")
        .limit(limit)
    )
    if job_id is not None:
        query = query.eq("job_id", job_id)
    if cursor:
        query = query.gt("id", cursor)
    candidates = _rows(query.execute())

    updated = 0
    for row in candidates:
        response = (
            client.table("job_quotes")
            .update({"status": "expired"})
            .eq("id", str(row["id"]))
            .eq("status", "submitted")
            # The row is reused when the provider sends a new price: never end that one.
            .lte("expires_at", instant.isoformat())
            .execute()
        )
        data = getattr(response, "data", None)
        if isinstance(data, list) and data:
            updated += 1
        elif isinstance(data, dict) and data:
            updated += 1

    next_cursor: str | None = None
    if len(candidates) >= limit and candidates:
        next_cursor = str(candidates[-1]["id"])
    return updated, next_cursor
