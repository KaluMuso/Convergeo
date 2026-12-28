"""Admin target search finds a listing by the name buyers see."""

from __future__ import annotations

from app.services.catalog_visibility import search_targets
from tests.test_home_feed import FakeClient

VENDOR = "bbbbbbbb-0000-4000-8000-000000000001"


def _client() -> FakeClient:
    client = FakeClient()
    client.table("vendors").rows = [{"id": VENDOR, "status": "active"}]
    client.table("products").rows = [
        {"id": "p-1", "name": "Solar Lamp"},
        {"id": "p-2", "name": "Kettle"},
    ]
    client.table("vendor_listings").rows = [
        {"id": listing, "status": "active", "vendor_id": VENDOR, "title_override": title, **extra}
        for listing, title, extra in (
            ("l-1", None, {"product_id": "p-1"}),
            ("l-2", "Lamp for camping", {"product_id": "p-2"}),
            ("l-3", "Bright solar lamp", {"product_id": "p-1"}),
            ("l-4", None, {"product_id": "p-2"}),
        )
    ]
    return client


def test_listing_is_found_by_product_name_or_its_own_title() -> None:
    rows = search_targets(_client(), "listing", "lamp")
    assert {row["id"]: row["label"] for row in rows} == {
        "l-1": "Solar Lamp",
        "l-2": "Lamp for camping",
        "l-3": "Bright solar lamp",
    }
    assert len(rows) == 3
    assert all(row["visible"] for row in rows)


def test_no_match_and_limit() -> None:
    assert search_targets(_client(), "listing", "bicycle") == []
    assert len(search_targets(_client(), "listing", "lamp", limit=2)) == 2
