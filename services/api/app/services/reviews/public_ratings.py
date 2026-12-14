"""Public star ratings read from ``review_aggregates`` (M15-P02).

Cards, PDP, and vendor pages display the arithmetic mean ``rating_sum / rating_count``
with an exact integer review count. Bayesian ``rating_bayes`` is for search ranking only.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from app.services.db_chunk import chunked_in_query

EntityKind = Literal["product", "listing", "vendor"]


@dataclass(frozen=True, slots=True)
class PublicRating:
    rating_avg: float | None
    rating_count: int


def arithmetic_public_rating(rating_sum: int, rating_count: int) -> PublicRating:
    if rating_count <= 0:
        return PublicRating(rating_avg=None, rating_count=0)
    return PublicRating(
        rating_avg=round(rating_sum / rating_count, 1),
        rating_count=rating_count,
    )


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)]


def load_public_ratings(
    client: Any,
    entity_kind: EntityKind,
    entity_ids: list[str],
) -> dict[str, PublicRating]:
    """Load arithmetic rating + count for each entity from ``review_aggregates``."""
    if not entity_ids:
        return {}

    unique_ids = list(dict.fromkeys(entity_ids))
    rows = chunked_in_query(
        unique_ids,
        run=lambda chunk: (
            client.table("review_aggregates")
            .select("entity_id, rating_count, rating_sum")
            .eq("entity_kind", entity_kind)
            .in_("entity_id", chunk)
            .execute()
        ),
    )

    result: dict[str, PublicRating] = {
        entity_id: PublicRating(rating_avg=None, rating_count=0) for entity_id in unique_ids
    }
    for row in rows:
        entity_id = str(row.get("entity_id") or "")
        if entity_id not in result:
            continue
        count = int(row.get("rating_count") or 0)
        total = int(row.get("rating_sum") or 0)
        result[entity_id] = arithmetic_public_rating(total, count)
    return result
