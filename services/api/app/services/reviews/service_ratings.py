"""Star averages for service providers, from published service reviews.

Service reviews belong to the provider vendor of a completed job. They are separate from
the product review aggregates.
"""

from __future__ import annotations

from typing import Any


def fetch_service_ratings(client: Any, vendor_ids: list[str]) -> dict[str, tuple[float, int]]:
    """Published-review average and count per vendor (reviews attribute to the provider).

    A read failure degrades to "no ratings": a page must not break on this extra.
    """
    if not vendor_ids:
        return {}
    try:
        data = (
            client.table("service_reviews")
            .select("provider_vendor_id, rating")
            .in_("provider_vendor_id", vendor_ids)
            .eq("status", "published")
            .execute()
            .data
        )
    except Exception:
        return {}
    ratings: dict[str, list[int]] = {}
    for row in data if isinstance(data, list) else []:
        rating = row.get("rating") if isinstance(row, dict) else None
        if isinstance(rating, int) and not isinstance(rating, bool):
            ratings.setdefault(str(row.get("provider_vendor_id")), []).append(rating)
    return {vid: (round(sum(v) / len(v), 2), len(v)) for vid, v in ratings.items() if v}
