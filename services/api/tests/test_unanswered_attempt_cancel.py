"""Unanswered Mobile Money attempts: cancel only after Lenco says nothing was collected."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from app.services.orders import state as order_state
from app.services.orders.state import ActorRole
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
        self.filters: list[tuple[str, list[Any]]] = []

    def select(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def eq(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def in_(self, column: str, values: list[Any]) -> _Query:
        self.filters.append((column, values))
        return self

    def execute(self) -> Any:
        rows = [
            row
            for row in self._rows
            if all(row.get(column, values[0]) in values for column, values in self.filters)
        ]
        return SimpleNamespace(data=rows)


class _Service:
    def __init__(self, payments: list[dict[str, Any]], orders: list[dict[str, Any]]) -> None:
        self.client = self
        self._tables = {"payments": payments, "orders": orders}

    def table(self, name: str) -> _Query:
        return _Query(self._tables[name])


def _payment(age_seconds: int, status: str = "initiated", rail: str = "mtn") -> dict[str, Any]:
    return {
        "id": "5730852a-9f85-482f-8d82-d8a3833d84ea",
        "lenco_reference": "ord-ref",
        "status": status,
        "rail": rail,
        "created_at": (NOW - timedelta(seconds=age_seconds)).isoformat(),
    }


def _order(order_id: str = "13645793-dddb-4b17-ad6e-e2e7f52fc3b2", **kw: Any) -> dict[str, Any]:
    return {"id": order_id, "status": "placed", "cod": False, **kw}


def _lenco(
    outcome: ProviderOutcome | None, *, boom: bool = False, reference: str | None = "ord-ref"
) -> Any:
    async def query(_request: QueryStatusRequest) -> Any:
        if boom:
            raise PaymentProviderError("provider_down", "down")
        return SimpleNamespace(outcome=outcome, requested_reference=reference)

    return query


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[Any]]:
    seen: dict[str, list[Any]] = {"payments": [], "orders": []}

    def fake_apply(_service: Any, **kwargs: Any) -> None:
        seen["payments"].append((kwargs["payment_id"], kwargs["incoming_status"]))

    def fake_transition(**kwargs: Any) -> None:
        seen["orders"].append((kwargs["order_id"], kwargs["event"], kwargs["actor_role"]))

    monkeypatch.setattr(unanswered, "apply_payment_status", fake_apply)
    # Pay-later: closing an attempt must never cancel an order. Any call is recorded and
    # every test asserts ``calls["orders"]`` stays empty.
    monkeypatch.setattr(order_state, "transition_order", fake_transition)
    return seen


async def _run(
    service: _Service, query: Any, *, min_age: int = BUYER_MIN_AGE_SECONDS, role: ActorRole
) -> UnansweredOutcome:
    return await cancel_unanswered_attempt(
        service,
        checkout_group_id=GROUP,
        actor_role=role,
        actor_id=CUSTOMER,
        min_age_seconds=min_age,
        query_status=query,
        now=NOW,
    )


@pytest.mark.asyncio
async def test_closes_attempt_but_keeps_order_awaiting_payment(
    calls: dict[str, list[Any]],
) -> None:
    service = _Service([_payment(120)], [_order()])
    outcome = await _run(service, _lenco(ProviderOutcome.PENDING), role=ActorRole.CUSTOMER)
    assert outcome == UnansweredOutcome.CANCELLED
    assert calls["payments"] == [("5730852a-9f85-482f-8d82-d8a3833d84ea", PaymentStatus.CANCELLED)]
    assert calls["orders"] == []  # the order stays placed so the buyer can pay again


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
    assert calls["payments"] and calls["orders"] == []


@pytest.mark.asyncio
async def test_no_waiting_attempt_is_not_applicable(calls: dict[str, list[Any]]) -> None:
    service = _Service([], [_order()])
    outcome = await _run(service, _lenco(ProviderOutcome.PENDING), role=ActorRole.CUSTOMER)
    assert outcome == UnansweredOutcome.NOT_APPLICABLE


@pytest.mark.asyncio
async def test_card_attempts_are_never_cancelled(calls: dict[str, list[Any]]) -> None:
    service = _Service([_payment(3_600, rail="card")], [_order()])
    outcome = await _run(service, _lenco(ProviderOutcome.PENDING), role=ActorRole.CUSTOMER)
    assert outcome == UnansweredOutcome.NOT_APPLICABLE
    assert calls == {"payments": [], "orders": []}


@pytest.mark.asyncio
async def test_lenco_answer_for_another_reference_is_not_trusted(
    calls: dict[str, list[Any]],
) -> None:
    service = _Service([_payment(120)], [_order()])
    outcome = await _run(
        service, _lenco(ProviderOutcome.NOT_FOUND, reference="ord-other"), role=ActorRole.CUSTOMER
    )
    assert outcome == UnansweredOutcome.UNVERIFIED
    assert calls == {"payments": [], "orders": []}


@pytest.mark.asyncio
async def test_payment_that_moved_concurrently_leaves_the_order_alone(
    monkeypatch: pytest.MonkeyPatch, calls: dict[str, list[Any]]
) -> None:
    from app.errors import AppError

    def refuse(*_a: Any, **_k: Any) -> None:
        raise AppError(code="payment.transition", message="moved", http_status=409)

    monkeypatch.setattr(unanswered, "apply_payment_status", refuse)
    service = _Service([_payment(120)], [_order()])
    outcome = await _run(service, _lenco(ProviderOutcome.PENDING), role=ActorRole.CUSTOMER)
    assert outcome == UnansweredOutcome.UNVERIFIED
    assert calls["orders"] == []


@pytest.mark.asyncio
async def test_already_cancelled_attempt_is_not_applicable_and_order_untouched(
    calls: dict[str, list[Any]],
) -> None:
    """Repeating the call after the attempt closed is a no-op (idempotent)."""
    service = _Service([_payment(120, status="cancelled")], [_order()])
    outcome = await _run(service, _lenco(ProviderOutcome.PENDING), role=ActorRole.CUSTOMER)
    assert outcome == UnansweredOutcome.NOT_APPLICABLE
    assert calls == {"payments": [], "orders": []}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("query", "expected"),
    [
        (_lenco(ProviderOutcome.SUCCESSFUL), UnansweredOutcome.COLLECTED),
        (_lenco(None), UnansweredOutcome.UNVERIFIED),
        (_lenco(None, boom=True), UnansweredOutcome.UNVERIFIED),
        (_lenco(ProviderOutcome.NOT_FOUND, reference="ord-other"), UnansweredOutcome.UNVERIFIED),
    ],
    ids=["successful", "unknown", "provider-error", "wrong-reference"],
)
@pytest.mark.parametrize("age", [JOB_MIN_AGE_SECONDS, JOB_MIN_AGE_SECONDS * 4])
async def test_job_never_cancels_unless_lenco_shows_nothing_collected(
    calls: dict[str, list[Any]], query: Any, expected: UnansweredOutcome, age: int
) -> None:
    """Expiry job (system actor, 30 min rule): no payment or order write without a clear verdict."""
    service = _Service([_payment(age)], [_order()])
    outcome = await _run(service, query, min_age=JOB_MIN_AGE_SECONDS, role=ActorRole.SYSTEM)
    assert outcome == expected
    assert calls == {"payments": [], "orders": []}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "second", [ProviderOutcome.SUCCESSFUL, None], ids=["successful", "unknown"]
)
async def test_one_collected_or_unknown_attempt_blocks_cancelling_the_whole_group(
    calls: dict[str, list[Any]], second: ProviderOutcome | None
) -> None:
    """Two waiting attempts: a pending first one stays if the second is not clear."""
    first = _payment(JOB_MIN_AGE_SECONDS + 60)
    other = {**first, "id": "9d6f3a0c-1a5e-4a43-9d8e-55c0d1a7e0aa", "lenco_reference": "ord-ref-2"}
    answers = {"ord-ref": ProviderOutcome.PENDING, "ord-ref-2": second}

    async def query(request: QueryStatusRequest) -> Any:
        return SimpleNamespace(
            outcome=answers[request.reference], requested_reference=request.reference
        )

    service = _Service([first, other], [_order()])
    outcome = await _run(service, query, min_age=JOB_MIN_AGE_SECONDS, role=ActorRole.SYSTEM)
    assert outcome in (UnansweredOutcome.COLLECTED, UnansweredOutcome.UNVERIFIED)
    assert calls == {"payments": [], "orders": []}
