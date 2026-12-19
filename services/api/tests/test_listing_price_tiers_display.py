"""Display metadata for wholesale tiers on read paths (not cart merge pricing)."""

from __future__ import annotations

from app.services.listings.price_tiers import normalized_price_tiers, price_tiers_for_response


def test_normalized_price_tiers_rejects_invalid_rows() -> None:
    assert normalized_price_tiers([{"min_qty": 1, "price_ngwee": 100}]) == [
        {"min_qty": 1, "price_ngwee": 100}
    ]
    assert normalized_price_tiers([{"min_qty": 0, "price_ngwee": 100}]) is None
    assert normalized_price_tiers("bad") is None


def test_price_tiers_hidden_from_guests() -> None:
    row = {
        "wholesale": True,
        "price_tiers": [{"min_qty": 10, "price_ngwee": 4_000}],
    }
    assert price_tiers_for_response(row, include_wholesale=False) is None
    assert price_tiers_for_response(row, include_wholesale=True) == [
        {"min_qty": 10, "price_ngwee": 4_000}
    ]