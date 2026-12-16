"""#1550: a cart edit frees the buyer's own unordered checkout hold (Postgres-free)."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
from app.errors import AppError
from app.routers import cart as cart_router
from app.routers import checkout as checkout_router

USER = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
LISTING = "33333333-3333-4333-8333-333333333333"
SESSION = "44444444-4444-4444-8444-444444444444"


class _Chain:
    def __init__(self, data: list[dict[str, Any]]) -> None:
        self._data = data

    def __getattr__(self, _name: str) -> Any:
        return lambda *a, **k: self

    def execute(self) -> Any:
        return MagicMock(data=self._data)


class _Client:
    def __init__(self, rows: list[dict[str, Any]] | None = None) -> None:
        self._rows = [{"id": "x"}] if rows is None else rows

    def table(self, _name: str) -> _Chain:
        return _Chain(self._rows)


def _owner(user_id: str | None = USER) -> cart_router.CartOwner:
    return cart_router.CartOwner(
        cart_id="cart-1", user_id=user_id, guest_token=None, is_guest=user_id is None
    )


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []

    def fake_supersede(uid: str) -> int:
        seen.append(uid)
        return 1

    monkeypatch.setattr(checkout_router, "_supersede_own_pending_sessions", fake_supersede)
    monkeypatch.setattr(cart_router, "_db_client_for_owner", lambda *a, **k: _Client())
    monkeypatch.setattr(cart_router, "service_db_client", lambda: _Client())
    monkeypatch.setattr(cart_router, "_extract_bearer_token", lambda r: None)
    monkeypatch.setattr(cart_router, "_fetch_cart_items", lambda c, i: [])
    monkeypatch.setattr(cart_router, "fetch_listings_for_items", lambda i: {})
    monkeypatch.setattr(cart_router, "_business_eligible_for_user", lambda u: False)
    monkeypatch.setattr(
        cart_router,
        "_cart_response",
        lambda **k: cart_router.CartResponse(
            cart_id="cart-1", items=[], vendor_groups=[], subtotal_ngwee=0
        ),
    )
    return seen


def test_removing_a_line_releases_the_buyers_own_hold(calls: list[str]) -> None:
    cart_router.remove_cart_item(LISTING, _owner(), MagicMock(), MagicMock())
    assert calls == [USER]


def test_save_for_later_releases_the_buyers_own_hold(calls: list[str]) -> None:
    cart_router.save_cart_item_for_later(LISTING, _owner(), MagicMock(), MagicMock())
    assert calls == [USER]


def test_save_for_later_when_wishlist_disabled_returns_404_and_keeps_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    deleted: list[str] = []

    class _CartChain(_Chain):
        def delete(self) -> _CartChain:
            deleted.append("delete")
            return self

    class _CartClient(_Client):
        def table(self, name: str) -> _Chain:
            if name == "cart_items":
                return _CartChain([{"id": "line-1"}])
            return super().table(name)

    def _disabled(*_a: object, **_k: object) -> None:
        raise AppError(
            code="feature_disabled",
            message="This feature is not available",
            http_status=404,
            details={"flag": "wishlist"},
        )

    monkeypatch.setattr(cart_router, "_db_client_for_owner", lambda *a, **k: _CartClient())
    monkeypatch.setattr(cart_router, "require_pilot_hide", _disabled)
    with pytest.raises(AppError) as excinfo:
        cart_router.save_cart_item_for_later(LISTING, _owner(), MagicMock(), MagicMock())
    assert excinfo.value.code == "feature_disabled"
    assert deleted == []


def test_lowering_a_quantity_releases_the_buyers_own_hold(
    calls: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    listing = {"id": LISTING}
    monkeypatch.setattr(cart_router, "_business_eligible_for_user", lambda u: False)
    monkeypatch.setattr(cart_router, "fetch_listing", lambda *a, **k: listing)
    monkeypatch.setattr(cart_router, "_variant_set_for", lambda *a, **k: None)
    monkeypatch.setattr(cart_router, "resolve_variant_for_purchase", lambda *a, **k: None)
    monkeypatch.setattr(cart_router, "overlay_listing_for_variant", lambda raw, *a, **k: raw)
    monkeypatch.setattr(cart_router, "_resolve_line_location_id", lambda *a, **k: None)
    monkeypatch.setattr(cart_router, "validate_item_qty_for_listing", lambda **k: (100, False))
    monkeypatch.setattr(cart_router, "_enforce_listing_cart_rules", lambda *a, **k: None)
    cart_router.update_cart_item(
        LISTING, cart_router.CartItemUpdate(qty=1), _owner(), MagicMock(), MagicMock()
    )
    assert calls == [USER]


def test_a_failed_remove_404_releases_nothing(
    calls: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cart_router, "_db_client_for_owner", lambda *a, **k: _Client([]))
    with pytest.raises(AppError) as excinfo:
        cart_router.remove_cart_item(LISTING, _owner(), MagicMock(), MagicMock())
    assert excinfo.value.http_status == 404
    assert calls == []


def test_guest_cart_edit_touches_no_holds(calls: list[str]) -> None:
    cart_router.remove_cart_item(LISTING, _owner(None), MagicMock(), MagicMock())
    assert calls == []


def test_release_failure_never_breaks_the_cart_edit(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_uid: str) -> int:
        raise RuntimeError("db down")

    monkeypatch.setattr(checkout_router, "_supersede_own_pending_sessions", boom)
    cart_router._free_own_checkout_holds(_owner())  # must not raise
