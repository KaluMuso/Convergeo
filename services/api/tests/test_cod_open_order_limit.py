from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from app.errors import AppError
from app.services.pilot_limits import enforce_one_open_cod_order

ME = "11111111-1111-1111-1111-111111111111"
OTHER = "22222222-2222-2222-2222-222222222222"
NEW_GROUP = "aaaaaaaa-0000-0000-0000-000000000001"


class _Not:
    def __init__(self, q: _Query) -> None:
        self.q = q

    def in_(self, col: str, values: list[Any]) -> _Query:
        return _Query([r for r in self.q.rows if r.get(col) not in values])


class _Query:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    @property
    def not_(self) -> _Not:
        return _Not(self)

    def select(self, *_: Any, **__: Any) -> _Query:
        return self

    def eq(self, col: str, value: Any) -> _Query:
        return _Query([r for r in self.rows if r.get(col) == value])

    def neq(self, col: str, value: Any) -> _Query:
        return _Query([r for r in self.rows if r.get(col) != value])

    def in_(self, col: str, values: list[Any]) -> _Query:
        return _Query([r for r in self.rows if r.get(col) in values])

    def limit(self, n: int) -> _Query:
        return _Query(self.rows[:n])

    def execute(self) -> Any:
        return SimpleNamespace(data=self.rows)


class _Client:
    def __init__(self, orders: list[dict[str, Any]], pin_queue: tuple[str, ...] = ()) -> None:
        self.tables = {
            "orders": orders,
            "delivery_pin_admin_queue": [{"order_id": order_id} for order_id in pin_queue],
        }

    def table(self, name: str) -> _Query:
        return _Query(self.tables[name])


def _order(
    status: str = "placed", *, cod: bool = True, customer: str = ME, group: str = "g1"
) -> dict[str, Any]:
    return {
        "id": f"o-{status}-{group}",
        "customer_id": customer,
        "cod": cod,
        "status": status,
        "checkout_group_id": group,
    }


@pytest.mark.parametrize("status", ["placed", "confirmed", "processing", "ready", "shipped"])
def test_second_open_cod_order_is_rejected(status: str) -> None:
    client = _Client([_order(status)])
    with pytest.raises(AppError) as exc:
        enforce_one_open_cod_order(client, customer_id=ME, checkout_group_id=NEW_GROUP)
    assert exc.value.code == "checkout.cod_open_order_limit"
    assert exc.value.http_status == 422
    assert exc.value.details["message_key"] == "checkout.payment.codOpenOrderLimit"


@pytest.mark.parametrize("status", ["delivered", "completed", "cancelled"])
def test_closed_cod_order_does_not_block(status: str) -> None:
    enforce_one_open_cod_order(
        _Client([_order(status)]), customer_id=ME, checkout_group_id=NEW_GROUP
    )


def test_other_customer_and_non_cod_orders_do_not_block() -> None:
    client = _Client([_order(customer=OTHER), _order(cod=False, group="g2")])
    enforce_one_open_cod_order(client, customer_id=ME, checkout_group_id=NEW_GROUP)


def test_retry_of_same_checkout_is_not_blocked_by_itself() -> None:
    client = _Client([_order(group=NEW_GROUP)])
    enforce_one_open_cod_order(client, customer_id=ME, checkout_group_id=NEW_GROUP)


def test_order_waiting_for_an_admin_over_a_missing_pin_does_not_block() -> None:
    held = _order("shipped", group="g1")
    client = _Client([held], pin_queue=(held["id"],))
    enforce_one_open_cod_order(client, customer_id=ME, checkout_group_id=NEW_GROUP)


def test_another_open_order_still_blocks_beside_a_waiting_one() -> None:
    held, open_order = _order("shipped", group="g1"), _order("placed", group="g2")
    client = _Client([held, open_order], pin_queue=(held["id"],))
    with pytest.raises(AppError) as exc:
        enforce_one_open_cod_order(client, customer_id=ME, checkout_group_id=NEW_GROUP)
    assert exc.value.code == "checkout.cod_open_order_limit"


class _Stop(Exception):
    pass


def _drive(monkeypatch: pytest.MonkeyPatch, method: str, check: Any) -> list[str]:
    from app.services.orders import create as mod

    calls: list[str] = []

    def recorder(client: Any, *, customer_id: str, checkout_group_id: str) -> None:
        calls.append(customer_id)
        check()

    def stop(**_: Any) -> None:
        raise _Stop

    monkeypatch.setattr(mod, "_fetch_existing_by_idempotency_key", lambda *a, **k: None)
    monkeypatch.setattr(
        mod,
        "_fetch_checkout_session",
        lambda *a, **k: {"status": "pending", "idempotency_key": "k"},
    )
    monkeypatch.setattr(mod, "_is_ordered", lambda *a, **k: False)
    monkeypatch.setattr(mod, "_session_expired", lambda *a, **k: False)
    monkeypatch.setattr(mod, "enforce_pilot_limits", lambda *a, **k: None)
    monkeypatch.setattr(mod, "enforce_one_open_cod_order", recorder)
    monkeypatch.setattr(mod, "_validate_vendor_groups", stop)
    with pytest.raises(_Stop):
        mod.create_orders_atomic(
            client=object(),
            customer_id=ME,
            session_id=NEW_GROUP,
            idempotency_key="k",
            payment_method=method,  # type: ignore[arg-type]
            cart_lines=[],
            vendor_groups=[],
        )
    return calls


def test_create_orders_atomic_checks_cod_only(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _drive(monkeypatch, "cod", lambda: None) == [ME]
    assert _drive(monkeypatch, "momo", lambda: None) == []
    assert _drive(monkeypatch, "card", lambda: None) == []


def test_cod_check_error_refuses_checkout(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom() -> None:
        raise RuntimeError("db down")

    from app.services.orders import create as mod  # noqa: F401

    with pytest.raises(RuntimeError):
        _drive(monkeypatch, "cod", boom)


def test_malformed_response_fails_closed() -> None:
    class _Bad(_Query):
        def execute(self) -> Any:
            return SimpleNamespace(data=None)

        def select(self, *_: Any, **__: Any) -> _Bad:
            return self

        def eq(self, *_: Any) -> _Bad:
            return self

        def neq(self, *_: Any) -> _Bad:
            return self

        def limit(self, _: int) -> _Bad:
            return self

        @property
        def not_(self) -> Any:
            return SimpleNamespace(in_=lambda *_: self)

    class _BadClient:
        def table(self, _: str) -> _Bad:
            return _Bad([])

    with pytest.raises(AppError) as exc:
        enforce_one_open_cod_order(_BadClient(), customer_id=ME, checkout_group_id=NEW_GROUP)
    assert exc.value.http_status == 503


def test_transaction_guard_takes_customer_lock_and_rechecks() -> None:
    from app.services.pilot_limits import COD_OPEN_ORDER_MARKER, cod_open_order_guard_sql

    sql = cod_open_order_guard_sql(f"'{ME}'::uuid", f"'{NEW_GROUP}'::uuid")
    assert "pg_advisory_xact_lock" in sql
    assert COD_OPEN_ORDER_MARKER in sql
    assert "NOT IN ('delivered', 'completed', 'cancelled')" in sql


def test_transaction_marker_maps_to_the_same_422(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.orders import create as mod
    from app.services.pilot_limits import COD_OPEN_ORDER_MARKER

    monkeypatch.setattr(
        mod,
        "run_sql_script",
        lambda _script: SimpleNamespace(ok=False, rows=[], error=f"ERROR: {COD_OPEN_ORDER_MARKER}"),
    )
    # Reach the SQL step with every earlier stage stubbed.
    stubs: dict[str, object] = {
        "_fetch_existing_by_idempotency_key": None,
        "_is_ordered": False,
        "_session_expired": False,
        "_load_commission_rates": {},
        "_load_listing_commission_keys": {},
        "_load_product_ids": {},
        "_load_vendor_owner_ids": {},
        "_load_product_names": {},
        "enforce_pilot_limits": None,
        "enforce_one_open_cod_order": None,
    }
    for name, value in stubs.items():
        monkeypatch.setattr(mod, name, lambda *a, _v=value, **k: _v)
    monkeypatch.setattr(
        mod,
        "_fetch_checkout_session",
        lambda *a, **k: {
            "status": "pending",
            "idempotency_key": "k",
            "subtotal_ngwee": 100,
            "delivery_fee_ngwee": 0,
            "total_ngwee": 100,
        },
    )
    vendor = "33333333-3333-3333-3333-333333333333"
    listing = "44444444-4444-4444-4444-444444444444"
    line = mod.CartLineInput(
        cart_item_id="55555555-5555-5555-5555-555555555555",
        listing_id=listing,
        vendor_id=vendor,
        qty=1,
        unit_price_ngwee=100,
        title_snapshot=None,
    )
    group = mod.VendorFulfilmentInput(
        vendor_id=vendor,
        fulfilment="pickup",
        delivery_zone=None,
        delivery_fee_ngwee=0,
        subtotal_ngwee=100,
    )
    with pytest.raises(AppError) as exc:
        mod.create_orders_atomic(
            client=object(),
            customer_id=ME,
            session_id=NEW_GROUP,
            idempotency_key="k",
            payment_method="cod",
            cart_lines=[line],
            vendor_groups=[group],
        )
    assert exc.value.code == "checkout.cod_open_order_limit"
    assert exc.value.http_status == 422
