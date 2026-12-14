"""#1550: a cart edit frees the buyer's own unordered checkout hold (Postgres-free)."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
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
    def table(self, _name: str) -> _Chain:
        return _Chain([{"id": "x"}])


def _owner(user_id: str | None = USER) -> cart_router.CartOwner:
    return cart_router.CartOwner(
        cart_id="cart-1", user_id=user_id, guest_token=None, is_guest=user_id is None
    )


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []
    monkeypatch.setattr(
        checkout_router, "_supersede_own_pending_sessions", lambda uid: seen.append(uid) or 1
    )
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


def test_guest_cart_edit_touches_no_holds(calls: list[str]) -> None:
    cart_router.remove_cart_item(LISTING, _owner(None), MagicMock(), MagicMock())
    assert calls == []


def test_release_failure_never_breaks_the_cart_edit(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_uid: str) -> int:
        raise RuntimeError("db down")

    monkeypatch.setattr(checkout_router, "_supersede_own_pending_sessions", boom)
    cart_router._free_own_checkout_holds(_owner())  # must not raise


def test_supersede_is_scoped_to_the_caller_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the caller's own sessions are selected; their holds alone are released."""
    scripts: list[str] = []
    released: list[tuple[str, str]] = []

    def fake_sql(script: str) -> Any:
        scripts.append(script)
        return MagicMock(ok=True, rows=[SESSION], error=None)

    monkeypatch.setattr(checkout_router, "run_sql_script", fake_sql)
    monkeypatch.setattr(
        checkout_router,
        "_release_session_holds",
        lambda sid: released.append(("session", sid)) or 1,
    )
    assert checkout_router._supersede_own_pending_sessions(USER) == 1
    assert released == [("session", SESSION)]
    sql = scripts[0]
    assert f"cg.customer_id = '{USER}'::uuid" in sql
    assert OTHER not in sql
    # Never touches a session that already produced an order or payment.
    assert "NOT EXISTS (SELECT 1 FROM public.orders" in sql
    assert "NOT EXISTS (SELECT 1 FROM public.payments" in sql
