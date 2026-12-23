from __future__ import annotations

from app.services.catalog.electronics_spec import (
    installation_facet_value,
    product_brand_value,
)


def test_installation_facet_value() -> None:
    assert installation_facet_value({"spec": {"installation_available": "yes"}}) == "yes"
    assert installation_facet_value({"spec": {"installation_available": "no"}}) == "no"
    assert installation_facet_value({"spec": {}}) is None
    assert installation_facet_value(None) is None


def test_product_brand_value() -> None:
    assert product_brand_value({"brand": " Samsung "}) == "Samsung"
    assert product_brand_value({"brand": ""}) is None
