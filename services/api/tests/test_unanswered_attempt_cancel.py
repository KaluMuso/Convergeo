"""Unanswered Mobile Money attempts: cancel only after Lenco says nothing was collected."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from app.services.orders.state import ActorRole, OrderEvent
from app.services.payments import unanswered
from app.services.payments.base import (
    PaymentProviderError,
    ProviderOutcome,
    QueryStatusRequest,
)
from app.services.payments.state import PaymentStatus
from app.services.payments.unanswered import (
    BUYER_MIN_AGE_SECONDS,
    JOB_MIN_AGE_SECONDS,
    UnansweredOutcome,
    cancel_unanswered_attempt,
)

NOW = datetime(2026, 12, 6, 11, 0, tzinfo=UTC)
GROUP = "df4ee652-7fc0-4254-b286-a4f25ed207b8"
CUSTOMER = "7ca8e9f4-4fc7-487d-bb43-069f3b0dcddf"


class _Query:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def select(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def eq(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def in_(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def execute(self) -> Any:
        return SimpleNamespace(data=self._rows)


class _Service:
    def __init__(self, payments: list[dict[str, Any]], orders: list[dict[str, Any]]) -> None:
        self.client = self
        self._tables = {"payments": payments, "orders": orders}

    def table(self, name: str) -> _Query:
        return _Query(self._tables[name])


def _payment(age_seconds: int, status: str = "initiated") -> dict[str, Any]:
    return {
        "id": "5730852a-9f85-482f-8d82-d8a3833d84ea",
        "lenco_reference": "ord-ref",
        "status": status,
        "created_at": (NOW - timedelta(seconds=age_seconds)).isoformat(),
    }


def _order(order_id: str = "13645793-dddb-4b17-ad6e-e2e7f52fc3b2", **kw: Any) -> dict[str, Any]:
    return {"id": order_id, "status": "placed", "cod": False, **kw}


def _lenco(outcome: ProviderOutcome | None, *, boom: bool = False) -> Any:
    async def query(_request: QueryStatusRequest) -> Any:
        if boom:
            raise PaymentProviderError("provider_down", "down")
        return SimpleNamespace(outcome=outcome)

    return query


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[Any]]:
    seen: dict[str, list[Any]] = {"payments": [], "orders": []}

    def fake_apply(_service: Any, **kwargs: Any) -> None:
        seen["payments"].append((kwargs["payment_id"], kwargs["incoming_status"]))

    def fake_transition(**kwargs: Any) -> None:
        seen["orders"].append((kwargs["order_id"], kwargs["event"], kwargs["actor_role"]))

    monkeypatch.setattr(unanswered, "apply_payment_status", fake_apply)
    monkeypatch.setattr(unanswered, "transition_order", fake_transition)
    return seen


async def _run(
    service: _Service, query: Any, *, min_age: int = BUYER_MIN_AGE_SECONDS, role: ActorRole
) -> UnansweredOutcome:
    return await cancel_unanswered_attempt(
        service,  # type: ignore[arg-type]
        checkout_group_id=GROUP,
        actor_role=role,
        actor_id=CUSTOMER,
        min_age_seconds=min_age,
        query_status=query,
        now=NOW,
    )


@pytest.mark.asyncio
async def test_cancels_attempt_and_order_when_lenco_shows_nothing_collected(
    calls: dict[str, list[Any]],
) -> None:
    service = _Service([_payment(120)], [_order()])
    outcome = await _run(service, _lenco(ProviderOutcome.PENDING), role=ActorRole.CUSTOMER)
    assert outcome == UnansweredOutcome.CANCELLED
    assert calls["payments"] == [("5730852a-9f85-482f-8d82-d8a3833d84ea", PaymentStatus.CANCELLED)]
    assert calls["orders"] == [
        ("13645793-dddb-4b17-ad6e-e2e7f52fc3b2", OrderEvent.CANCEL, ActorRole.CUSTOMER)
    ]


@pytest.mark.asyncio
async def test_not_found_at_lenco_counts_as_nothing_collected(calls: dict[str, list[Any]]) -> None:
    service = _Service([_payment(120)], [_order()])
    outcome = await _run(service, _lenco(ProviderOutcome.NOT_FOUND), role=ActorRole.CUSTOMER)
    assert outcome == UnansweredOutcome.CANCELLED


@pytest.mark.asyncio
async def test_collected_money_is_never_cancelled(calls: dict[str, list[Any]]) -> None:
    service = _Service([_payment(120)], [_order()])
    outcome = await _run(service, _lenco(ProviderOutcome.SUCCESSFUL), role=ActorRole.CUSTOMER)
    assert outcome == UnansweredOutcome.COLLECTED
    assert calls == {"payments": [], "orders": []}


@pytest.mark.asyncio
async def test_lenco_unreachable_cancels_nothing(calls: dict[str, list[Any]]) -> None:
    service = _Service([_payment(120)], [_order()])
    outcome = await _run(service, _lenco(None, boom=True), role=ActorRole.CUSTOMER)
    assert outcome == UnansweredOutcome.UNVERIFIED
    assert calls == {"payments": [], "orders": []}


@pytest.mark.asyncio
async def test_no_verdict_from_lenco_cancels_nothing(calls: dict[str, list[Any]]) -> None:
    service = _Service([_payment(120)], [_order()])
    outcome = await _run(service, _lenco(None), role=ActorRole.CUSTOMER)
    assert outcome == UnansweredOutcome.UNVERIFIED
    assert calls == {"payments": [], "orders": []}


@pytest.mark.asyncio
async def test_buyer_cannot_cancel_before_sixty_seconds(calls: dict[str, list[Any]]) -> None:
    service = _Service([_payment(BUYER_MIN_AGE_SECONDS - 1)], [_order()])
    outcome = await _run(service, _lenco(ProviderOutcome.PENDING), role=ActorRole.CUSTOMER)
    assert outcome == UnansweredOutcome.NOT_APPLICABLE
    assert calls == {"payments": [], "orders": []}


@pytest.mark.asyncio
async def test_job_leaves_attempts_younger_than_thirty_minutes(calls: dict[str, list[Any]]) -> None:
    service = _Service([_payment(JOB_MIN_AGE_SECONDS - 1)], [_order()])
    outcome = await _run(
        service,
        _lenco(ProviderOutcome.PENDING),
        min_age=JOB_MIN_AGE_SECONDS,
        role=ActorRole.SYSTEM,
    )
    assert outcome == UnansweredOutcome.NOT_APPLICABLE
    assert calls == {"payments": [], "orders": []}


@pytest.mark.asyncio
async def test_job_cancels_after_thirty_minutes_as_system(calls: dict[str, list[Any]]) -> None:
    service = _Service([_payment(JOB_MIN_AGE_SECONDS + 1)], [_order()])
    outcome = await _run(
        service,
        _lenco(ProviderOutcome.PENDING),
        min_age=JOB_MIN_AGE_SECONDS,
        role=ActorRole.SYSTEM,
    )
    assert outcome == UnansweredOutcome.CANCELLED
    assert calls["orders"][0][2] == ActorRole.SYSTEM


@pytest.mark.asyncio
async def test_no_waiting_attempt_is_not_applicable(calls: dict[str, list[Any]]) -> None:
    service = _Service([], [_order()])
    outcome = await _run(service, _lenco(ProviderOutcome.PENDING), role=ActorRole.CUSTOMER)
    assert outcome == UnansweredOutcome.NOT_APPLICABLE


@pytest.mark.asyncio
async def test_cod_and_non_placed_orders_are_not_cancelled(calls: dict[str, list[Any]]) -> None:
    service = _Service(
        [_payment(120)],
        [_order("a", cod=True), _order("b", status="confirmed"), _order("c")],
    )
    await _run(service, _lenco(ProviderOutcome.PENDING), role=ActorRole.CUSTOMER)
    assert [order_id for order_id, _e, _r in calls["orders"]] == ["c"]
