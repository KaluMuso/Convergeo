from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from app.errors import AppError
from app.services.pilot_limits import (
    DAILY_CUSTOMER_KEY,
    DAILY_PLATFORM_KEY,
    ORDER_KEY,
    clear_pilot_limits_cache,
    enforce_pilot_limits,
    lusaka_day_start_utc,
)

CUSTOMER = "11111111-1111-1111-1111-111111111111"
OTHER = "22222222-2222-2222-2222-222222222222"
NOW = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)  # 12:00 Lusaka
TODAY = "2026-12-04T09:00:00+00:00"
YESTERDAY = "2026-12-03T21:30:00+00:00"  # 23:30 Lusaka on the 3rd


class FakeQuery:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def select(self, *_: Any, **__: Any) -> FakeQuery:
        return self

    def in_(self, col: str, values: list[Any]) -> FakeQuery:
        return FakeQuery([r for r in self.rows if r.get(col) in values])

    def eq(self, col: str, value: Any) -> FakeQuery:
        return FakeQuery([r for r in self.rows if r.get(col) == value])

    def neq(self, col: str, value: Any) -> FakeQuery:
        return FakeQuery([r for r in self.rows if r.get(col) != value])

    def gte(self, col: str, value: str) -> FakeQuery:
        cutoff = datetime.fromisoformat(value)
        return FakeQuery([r for r in self.rows if datetime.fromisoformat(r[col]) >= cutoff])

    def execute(self) -> Any:
        return SimpleNamespace(data=self.rows)


class FakeClient:
    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {
            "platform_config": [{"key": k, "value": v} for k, v in (config or {}).items()],
            "checkout_groups": [],
            "orders": [],
        }

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self.tables[name])

    def add_group(
        self,
        gid: str,
        total: int,
        *,
        customer: str = CUSTOMER,
        status: str = "completed",
        order_status: str | None = "placed",
        created_at: str = TODAY,
        cod: bool = False,
    ) -> None:
        self.tables["checkout_groups"].append(
            {
                "id": gid,
                "customer_id": customer,
                "total_ngwee": total,
                "status": status,
                "created_at": created_at,
            }
        )
        if order_status is not None:
            self.tables["orders"].append(
                {"checkout_group_id": gid, "status": order_status, "cod": cod}
            )


@pytest.fixture(autouse=True)
def _clear_cache() -> Generator[None, None, None]:
    clear_pilot_limits_cache()
    yield
    clear_pilot_limits_cache()


def check(client: FakeClient, total: int, gid: str = "new") -> None:
    enforce_pilot_limits(
        client, customer_id=CUSTOMER, checkout_group_id=gid, total_ngwee=total, now=NOW
    )


def test_limits_off_when_unset() -> None:
    client = FakeClient()
    client.add_group("g1", 900_000_000)
    check(client, 999_999_999)  # no raise


@pytest.mark.parametrize("raw", [0, -5, "abc", None, True, 1.5])
def test_non_positive_or_invalid_config_means_off(raw: Any) -> None:
    client = FakeClient({ORDER_KEY: raw, DAILY_CUSTOMER_KEY: raw})
    check(client, 999_999_999)


def test_order_limit_boundary() -> None:
    client = FakeClient({ORDER_KEY: 100_000})
    check(client, 100_000)  # exactly K1,000 allowed
    with pytest.raises(AppError) as exc:
        check(client, 100_001)
    assert exc.value.code == "checkout.pilot_order_limit"
    assert exc.value.http_status == 422
    assert "K1,000" in exc.value.message
    assert exc.value.details["limit_ngwee"] == 100_000


def test_daily_limit_across_multiple_orders() -> None:
    client = FakeClient({DAILY_CUSTOMER_KEY: 500_000})
    client.add_group("g1", 100_000)
    client.add_group("g2", 100_000)
    client.add_group("g3", 100_000)
    client.add_group("g4", 100_000)
    check(client, 100_000)  # 400k + 100k == 500k allowed
    client.add_group("g5", 100_000)
    with pytest.raises(AppError) as exc:
        check(client, 1)
    assert exc.value.code == "checkout.pilot_daily_limit_customer"
    assert exc.value.details["remaining_ngwee"] == 0
    assert "K5,000" in exc.value.message


def test_unpaid_pay_later_holds_do_not_count_until_paid() -> None:
    """Awaiting-payment prepaid checkouts never use up the daily allowance."""
    client = FakeClient({DAILY_CUSTOMER_KEY: 500_000, DAILY_PLATFORM_KEY: 500_000})
    for index in range(6):
        client.add_group(f"unpaid{index}", 100_000, status="pending")
    check(client, 500_000)  # nothing counted: a full allowance remains
    client.add_group("paid", 100_000, status="completed")
    with pytest.raises(AppError):
        check(client, 500_000)  # once paid it counts: 100k + 500k > 500k


def test_pending_cash_on_delivery_still_counts() -> None:
    client = FakeClient({DAILY_CUSTOMER_KEY: 500_000})
    client.add_group("cod", 300_000, status="pending", cod=True)
    with pytest.raises(AppError) as exc:
        check(client, 300_000)
    assert exc.value.code == "checkout.pilot_daily_limit_customer"


def test_failed_cancelled_and_old_orders_do_not_count() -> None:
    client = FakeClient({DAILY_CUSTOMER_KEY: 500_000})
    client.add_group("expired", 300_000, status="expired", order_status=None)
    client.add_group("abandoned", 300_000, status="abandoned", order_status="cancelled")
    client.add_group("cancelled", 300_000, order_status="cancelled")
    client.add_group("yesterday", 300_000, created_at=YESTERDAY)
    client.add_group("someone-else", 300_000, customer=OTHER)
    check(client, 500_000)  # nothing counted: full allowance remains


def test_retry_of_same_group_is_not_double_counted() -> None:
    client = FakeClient({DAILY_CUSTOMER_KEY: 500_000})
    client.add_group("g1", 400_000)
    client.add_group("mine", 100_000, status="pending")
    check(client, 100_000, gid="mine")  # payment initiation for an already-ordered group


def test_platform_cap_counts_everyone() -> None:
    client = FakeClient({DAILY_PLATFORM_KEY: 300_000})
    client.add_group("a", 200_000, customer=OTHER)
    check(client, 100_000)
    with pytest.raises(AppError) as exc:
        check(client, 100_001)
    assert exc.value.code == "checkout.pilot_daily_limit_platform"
    assert "limit_ngwee" not in exc.value.details
    assert "remaining_ngwee" not in exc.value.details
    assert "300000" not in exc.value.message


def test_invalid_config_value_logs_warning(caplog: pytest.LogCaptureFixture) -> None:
    client = FakeClient({ORDER_KEY: "K1000"})
    with caplog.at_level("WARNING"):
        check(client, 999_999_999)  # limit off, but operator is told
    assert any(ORDER_KEY in r.getMessage() for r in caplog.records)


def test_day_boundary_is_lusaka_midnight() -> None:
    assert lusaka_day_start_utc(NOW) == datetime(2026, 12, 3, 22, 0, tzinfo=UTC)


def test_claim_payment_attempt_blocked_before_rpc(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.payments import initiate

    class Rpc:
        called = False

        def rpc(self, *_: Any, **__: Any) -> Any:
            Rpc.called = True
            raise AssertionError("claim RPC must not run when over the limit")

    class Client(FakeClient, Rpc):
        def table(self, name: str) -> FakeQuery:
            query = super().table(name)
            if name == "checkout_groups":
                return GroupQuery(query.rows)
            return query

    class GroupQuery(FakeQuery):
        def maybe_single(self) -> FakeQuery:
            return FakeQuery(self.rows[:1])

        def eq(self, col: str, value: Any) -> GroupQuery:
            return GroupQuery(super().eq(col, value).rows)

    client = Client({ORDER_KEY: 100_000})
    client.add_group("big", 150_000, status="pending")
    monkeypatch.setattr(initiate, "require_payments_enabled", lambda **_: None)
    service = SimpleNamespace(client=client)
    with pytest.raises(AppError) as exc:
        initiate.claim_payment_attempt(
            service,
            checkout_group_id="big",
            actor_id=CUSTOMER,
            payment_id="p",
            rail="mtn",
            reference="r",
            raw={},
        )
    assert exc.value.code == "checkout.pilot_order_limit"
    assert Rpc.called is False
