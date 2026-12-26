"""A service provider's number is not readable from search."""

from __future__ import annotations

import pytest
from app.services.search.private_numbers import hide_private_numbers
from tests.test_search_hit_images import _Client, _hit

SHOP, GOODS_SHOP, SERVICE, PRODUCT = "shop", "goods-shop", "service", "product"
TEXT = "Repairs. Call 0977 123 456"


@pytest.mark.parametrize("live", [True, False])
def test_numbers_leave_service_and_service_shop_hits(live: bool) -> None:
    client = _Client(
        {
            "feature_flags": [{"flag": "services_live", "enabled": live}],
            "services": [{"vendor_id": SHOP, "status": "active"}],
        }
    )
    hits = [
        _hit(kind, entity_id).model_copy(update={"body": TEXT})
        for kind, entity_id in [
            ("vendor", SHOP),
            ("vendor", GOODS_SHOP),
            ("service", SERVICE),
            ("product", PRODUCT),
        ]
    ]
    shown = {hit.entity_id: hit.body for hit in hide_private_numbers(client, hits)}
    assert shown == {
        SHOP: "Repairs. Call" if live else TEXT,
        GOODS_SHOP: TEXT,
        SERVICE: "Repairs. Call",
        PRODUCT: TEXT,
    }
