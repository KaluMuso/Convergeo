"""Which shops keep their phone number off public pages.

A provider's number is shared only with a customer who has paid for a job (see
``job_contacts``). So while services are open, a shop with a published service shows no number
on its public page, nor to another shop on the Source page. Pausing the service, or making it a
draft again, does not bring the number back: a job may still be waiting for payment. Goods-only
shops are not affected.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

from app.services.moderation.private_text import public_shop_row
from app.services.pilot_gate import SERVICES_LIVE_FLAG
from app.services.vendor_plans.resolver import flag_enabled

_CHUNK = 50


def shops_with_private_numbers(client: Any, vendor_ids: Collection[str]) -> frozenset[str]:
    """The given shops that offer services, or none while services are closed."""
    if not vendor_ids or not flag_enabled(client, SERVICES_LIVE_FLAG):
        return frozenset()
    ids = sorted(vendor_ids)
    found: set[str] = set()
    # In parts, so the answer stays under the database's row limit.
    for start in range(0, len(ids), _CHUNK):
        rows = (
            client.table("services")
            .select("vendor_id")
            .in_("vendor_id", ids[start : start + _CHUNK])
            .in_("status", ["active", "paused"])
            .execute()
            .data
        ) or []
        found.update(str(row["vendor_id"]) for row in rows if row.get("vendor_id"))
        # A shop that gave a price stays private, whatever happens to its services afterwards.
        others = [key for key in ids[start : start + _CHUNK] if key not in found]
        quotes = (
            client.table("job_quotes")
            .select("provider_vendor_id")
            .in_("provider_vendor_id", others)
            .in_("status", ["submitted", "accepted"])
            .execute()
            .data
        ) or []
        found.update(
            str(row["provider_vendor_id"]) for row in quotes if row.get("provider_vendor_id")
        )
    return frozenset(found)


def without_private_numbers(client: Any, shops: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The given ``vendors`` rows, with numbers taken out of a service shop's text."""
    private = shops_with_private_numbers(client, [str(row["id"]) for row in shops if row.get("id")])
    if not private:
        return shops
    return [public_shop_row(row) if str(row.get("id")) in private else row for row in shops]
