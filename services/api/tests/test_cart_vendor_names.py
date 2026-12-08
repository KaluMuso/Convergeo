"""Cart vendor groups carry the shop name (never just a raw vendor id)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from app.routers import cart as cart_router

VENDOR = "6950197c-029d-4c1f-a224-1a86b8463ead"


def _client(rows: object) -> MagicMock:
    client = MagicMock()
    query = client.table.return_value.select.return_value.in_.return_value
    query.execute.return_value = SimpleNamespace(data=rows)
    return client


def test_vendor_display_names_maps_id_to_shop_name(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client([{"id": VENDOR, "display_name": " Vergeo Gadgets "}])
    monkeypatch.setattr(cart_router, "service_db_client", lambda: client)
    assert cart_router._vendor_display_names([VENDOR, VENDOR, ""]) == {VENDOR: "Vergeo Gadgets"}


def test_blank_names_are_omitted(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client([{"id": VENDOR, "display_name": "  "}])
    monkeypatch.setattr(cart_router, "service_db_client", lambda: client)
    assert cart_router._vendor_display_names([VENDOR]) == {}


def test_lookup_failure_never_fails_the_cart(monkeypatch: pytest.MonkeyPatch) -> None:
    client = MagicMock()
    client.table.side_effect = RuntimeError("db down")
    monkeypatch.setattr(cart_router, "service_db_client", lambda: client)
    assert cart_router._vendor_display_names([VENDOR]) == {}


def test_vendor_group_response_exposes_vendor_name() -> None:
    group = cart_router.VendorGroupResponse(
        vendor_id=VENDOR,
        vendor_name="Vergeo Gadgets",
        items=[],
        subtotal_ngwee=0,
        delivery_eligible=False,
    )
    assert group.model_dump()["vendor_name"] == "Vergeo Gadgets"
