"""Search results without a service provider's phone number.

The index keeps a shop's description and a service's text as written, so a number in them would
be readable without paying for a job.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.services.moderation.private_text import strip_listing_text
from app.services.rfq.public_numbers import shops_with_private_numbers

if TYPE_CHECKING:
    from app.services.search import SearchHit


def hide_private_numbers(client: Any, hits: list[SearchHit]) -> list[SearchHit]:
    """Clean every service hit, and the hits of shops that offer services."""
    shops = shops_with_private_numbers(
        client, [hit.entity_id for hit in hits if hit.entity_kind == "vendor"]
    )
    return [
        hit.model_copy(
            update={"title": strip_listing_text(hit.title), "body": strip_listing_text(hit.body)}
        )
        if hit.entity_kind == "service" or (hit.entity_kind == "vendor" and hit.entity_id in shops)
        else hit
        for hit in hits
    ]
