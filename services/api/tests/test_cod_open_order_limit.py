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

    def limit(self, n: int) -> _Query:
        return _Query(self.rows[:n])

    def execute(self) -> Any:
        return SimpleNamespace(data=self.rows)


class _Client:
    def __init__(self, orders: list[dict[str, Any]]) -> None:
        self.orders = orders

    def table(self, name: str) -> _Query:
        assert name == "orders"
        return _Query(self.orders)


def _order(
    status: str = "placed", *, cod: bool = True, customer: str = ME, group: str = "g1"
) -> dict:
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
