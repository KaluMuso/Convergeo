"""Money-path sweep: order state-machine money guards + payout batch accounting (fakes only)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from app.errors import AppError
from app.services.db import SqlResult
from app.services.ledger.engine import LedgerError
from app.services.orders import state as st
from app.services.payouts import batching
from app.services.payouts.execution import PayoutExecutionResult, PayoutOutcome

ORDER = "11111111-1111-1111-1111-111111111111"
VENDOR_1 = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
VENDOR_2 = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
VENDOR_3 = "cccccccc-cccc-cccc-cccc-cccccccccccc"


def _snap(**kw: Any) -> st.OrderSnapshot:
    base: dict[str, Any] = {
        "id": ORDER,
        "status": st.OrderStatus.PLACED,
        "fulfilment": "delivery",
        "checkout_group_id": "g",
        "cod": False,
        "paid": False,
        "has_collected_money": False,
    }
    return st.OrderSnapshot(**{**base, **kw})


def _use(monkeypatch: pytest.MonkeyPatch, snap: st.OrderSnapshot | None) -> None:
    monkeypatch.setattr(st, "_fetch_order_snapshot", lambda *_a, **_k: snap)


# --- is_order_paid ----------------------------------------------------------


def test_is_order_paid_needs_collected_money_and_not_cod() -> None:
    assert st.is_order_paid(_snap(has_collected_money=True)) is True
    assert st.is_order_paid(_snap(has_collected_money=True, cod=True)) is False
    assert st.is_order_paid(_snap(has_collected_money=False)) is False


# --- actor id validation ----------------------------------------------------


def test_system_actor_must_use_system_id() -> None:
    st._validate_actor_id(st.ActorRole.SYSTEM, st.SYSTEM_ACTOR_ID)
    with pytest.raises(ValueError):
        st._validate_actor_id(st.ActorRole.SYSTEM, ORDER)


@pytest.mark.parametrize("role", [st.ActorRole.CUSTOMER, st.ActorRole.VENDOR, st.ActorRole.ADMIN])
def test_human_actor_needs_uuid(role: st.ActorRole) -> None:
    st._validate_actor_id(role, ORDER)
    with pytest.raises(ValueError):
        st._validate_actor_id(role, "1; DROP TABLE orders")


def test_sql_uuid_rejects_non_uuid() -> None:
    with pytest.raises(ValueError):
        st.sql_uuid("nope", "order_id")
    assert st.sql_uuid(ORDER, "order_id").startswith("'")


# --- resolve_transition -----------------------------------------------------


@pytest.mark.parametrize("status", [st.OrderStatus.COMPLETED, st.OrderStatus.CANCELLED])
def test_terminal_orders_accept_no_event(status: st.OrderStatus) -> None:
    for event in st.OrderEvent:
        for actor in st.ActorRole:
            for fulfilment in ("delivery", "pickup"):
                result = st.resolve_transition(
                    from_status=status, event=event, actor_role=actor, fulfilment=fulfilment
                )
                assert result.permitted is False


def test_customer_cannot_confirm_or_release() -> None:
    for event in (st.OrderEvent.CONFIRM, st.OrderEvent.AUTO_RELEASE):
        result = st.resolve_transition(
            from_status=st.OrderStatus.PLACED,
            event=event,
            actor_role=st.ActorRole.CUSTOMER,
            fulfilment="delivery",
        )
        assert result.permitted is False
        assert result.reason


def test_matrix_cases_are_exhaustive_and_agree_with_resolver() -> None:
    cases = st.all_matrix_cases()
    assert len(cases) == len(st._ALL_STATUSES) * len(st._ALL_EVENTS) * len(st._ALL_ACTORS) * 2
    assert any(c[-1] for c in cases)
    assert not any(
        c[-1] for c in cases if c[0] in (st.OrderStatus.COMPLETED, st.OrderStatus.CANCELLED)
    )


# --- check_order_transition: money guards ----------------------------------


def test_check_transition_missing_order_is_404(monkeypatch: pytest.MonkeyPatch) -> None:
    _use(monkeypatch, None)
    with pytest.raises(AppError) as exc:
        st.check_order_transition(
            order_id=ORDER, event=st.OrderEvent.CANCEL, actor_role=st.ActorRole.CUSTOMER
        )
    assert exc.value.http_status == 404


def test_paid_prepaid_cancel_requires_refund_path(monkeypatch: pytest.MonkeyPatch) -> None:
    _use(monkeypatch, _snap(has_collected_money=True, paid=True))
    for role in (st.ActorRole.CUSTOMER, st.ActorRole.SYSTEM):
        with pytest.raises(st.RefundPathRequiredError):
            st.check_order_transition(order_id=ORDER, event=st.OrderEvent.CANCEL, actor_role=role)


def test_refund_path_flag_ignored_for_customer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only admin/vendor may use the refund path; a customer cannot self-grant it."""
    _use(monkeypatch, _snap(has_collected_money=True, paid=True))
    with pytest.raises(st.RefundPathRequiredError):
        st.check_order_transition(
            order_id=ORDER,
            event=st.OrderEvent.CANCEL,
            actor_role=st.ActorRole.CUSTOMER,
            refund_path=True,
        )


def test_admin_refund_path_cancel_of_paid_order_is_allowed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _use(monkeypatch, _snap(has_collected_money=True, paid=True))
    snap, to = st.check_order_transition(
        order_id=ORDER,
        event=st.OrderEvent.CANCEL,
        actor_role=st.ActorRole.ADMIN,
        refund_path=True,
    )
    assert to == st.OrderStatus.CANCELLED
    assert snap.id == ORDER


def test_unpaid_prepaid_order_can_be_cancelled_by_customer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _use(monkeypatch, _snap())
    _, to = st.check_order_transition(
        order_id=ORDER, event=st.OrderEvent.CANCEL, actor_role=st.ActorRole.CUSTOMER
    )
    assert to == st.OrderStatus.CANCELLED


def test_cod_order_cancel_needs_no_refund_path(monkeypatch: pytest.MonkeyPatch) -> None:
    _use(monkeypatch, _snap(cod=True, has_collected_money=True))
    _, to = st.check_order_transition(
        order_id=ORDER, event=st.OrderEvent.CANCEL, actor_role=st.ActorRole.CUSTOMER
    )
    assert to == st.OrderStatus.CANCELLED


def test_vendor_cannot_progress_unpaid_prepaid_order(monkeypatch: pytest.MonkeyPatch) -> None:
    _use(monkeypatch, _snap(status=st.OrderStatus.PLACED, paid=False))
    with pytest.raises(st.PrepaidPaymentRequiredError):
        st.check_order_transition(
            order_id=ORDER, event=st.OrderEvent.CONFIRM, actor_role=st.ActorRole.VENDOR
        )


def test_vendor_can_confirm_paid_prepaid_and_cod(monkeypatch: pytest.MonkeyPatch) -> None:
    for snap in (_snap(paid=True), _snap(cod=True)):
        _use(monkeypatch, snap)
        _, to = st.check_order_transition(
            order_id=ORDER, event=st.OrderEvent.CONFIRM, actor_role=st.ActorRole.VENDOR
        )
        assert to == st.OrderStatus.CONFIRMED


def test_illegal_transition_is_rejected_before_money_rules(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _use(monkeypatch, _snap(status=st.OrderStatus.COMPLETED, paid=True, has_collected_money=True))
    with pytest.raises(st.OrderTransitionError):
        st.check_order_transition(
            order_id=ORDER,
            event=st.OrderEvent.CANCEL,
            actor_role=st.ActorRole.ADMIN,
            refund_path=True,
        )


# --- payout batch accounting -------------------------------------------------


class _Svc:
    def __init__(self, vendors: list[str]) -> None:
        self._vendors = vendors

    @property
    def client(self) -> _Svc:
        return self

    def table(self, _name: str) -> _Svc:
        return self

    def select(self, *_a: Any) -> _Svc:
        return self

    def eq(self, *_a: Any) -> _Svc:
        return self

    def limit(self, *_a: Any) -> _Svc:
        return self

    def execute(self) -> Any:
        return SimpleNamespace(data=[{"id": v, "status": "active"} for v in self._vendors])


def _result(outcome: PayoutOutcome, amount: int = 500) -> PayoutExecutionResult:
    return PayoutExecutionResult(
        payout_id="p",
        lenco_reference="pay-x",
        status=outcome.value,
        outcome=outcome,
        amount_ngwee=amount,
    )


async def _noop(*_a: Any, **_k: Any) -> Any:
    return None


def _wire(
    monkeypatch: pytest.MonkeyPatch,
    available: dict[str, int],
    outcomes: dict[str, PayoutOutcome | Exception],
    calls: list[str],
) -> None:
    monkeypatch.setattr(
        batching,
        "compute_eligibility",
        lambda _svc, v: SimpleNamespace(available_ngwee=available.get(v, 0)),
    )

    async def fake_exec(_svc: Any, *, vendor_id: str, amount_ngwee: Any, **_k: Any) -> Any:
        calls.append(vendor_id)
        assert amount_ngwee is None  # batch always sweeps the full available balance
        outcome = outcomes[vendor_id]
        if isinstance(outcome, Exception):
            raise outcome
        return _result(outcome)

    monkeypatch.setattr(batching, "execute_vendor_payout", fake_exec)


async def _run(svc: _Svc, **kw: Any) -> Any:
    return await batching.run_payout_batch(
        svc,
        resolve_account=_noop,
        initiate_momo_payout=_noop,
        initiate_bank_payout=_noop,
        **kw,
    )


@pytest.mark.anyio
async def test_batch_counts_every_outcome_and_isolates_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids = [
        VENDOR_1,
        VENDOR_2,
        VENDOR_3,
        "d" * 8 + "-dddd-dddd-dddd-" + "d" * 12,
        "e" * 8 + "-eeee-eeee-eeee-" + "e" * 12,
    ]
    outcomes: dict[str, PayoutOutcome | Exception] = {
        ids[0]: PayoutOutcome.PAID,
        ids[1]: RuntimeError("lenco down"),
        ids[2]: PayoutOutcome.HELD,
        ids[3]: PayoutOutcome.DEFERRED,
        ids[4]: PayoutOutcome.FAILED,
    }
    calls: list[str] = []
    _wire(monkeypatch, {i: 1_000 for i in ids}, outcomes, calls)
    stats, results = await _run(_Svc([]), vendor_ids=ids)
    assert (stats.paid, stats.held, stats.deferred, stats.failed) == (1, 1, 1, 2)
    assert stats.payouts_attempted == 5
    assert len(results) == 4  # the raising vendor produces no result
    assert calls == ids  # one failure did not stop the batch


@pytest.mark.anyio
async def test_batch_skips_vendors_below_minimum(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    _wire(
        monkeypatch,
        {VENDOR_1: 20_000, VENDOR_2: 19_999},
        {VENDOR_1: PayoutOutcome.PROCESSING, VENDOR_2: PayoutOutcome.PAID},
        calls,
    )
    stats, _ = await _run(_Svc([]), vendor_ids=[VENDOR_1, VENDOR_2], min_ngwee=20_000)
    assert (stats.processing, stats.skipped, stats.payouts_attempted) == (1, 1, 1)
    assert calls == [VENDOR_1]


@pytest.mark.anyio
async def test_batch_respects_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    ids = [VENDOR_1, VENDOR_2, VENDOR_3]
    _wire(monkeypatch, {i: 5 for i in ids}, {i: PayoutOutcome.PAID for i in ids}, calls)
    stats, _ = await _run(_Svc([]), vendor_ids=ids, limit=2)
    assert calls == ids[:2]
    assert stats.vendors_scanned == 3
    assert stats.paid == 2


def _sql(monkeypatch: pytest.MonkeyPatch, rows: list[str], *, ok: bool = True) -> list[str]:
    scripts: list[str] = []

    def fake(script: str) -> SqlResult:
        scripts.append(script)
        return SqlResult(ok=ok, rows=rows, error=None if ok else "boom")

    monkeypatch.setattr(batching, "run_sql_script", fake)
    return scripts


def test_discovery_keeps_only_candidates_with_available_balance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The ledger query returns VENDOR_1 and VENDOR_2 (both in credit). VENDOR_2's
    # balance is all reserved (available 0), so eligibility must drop it.
    _sql(monkeypatch, [VENDOR_1, VENDOR_2])
    avail = {VENDOR_1: 900, VENDOR_2: 0}
    monkeypatch.setattr(
        batching,
        "compute_eligibility",
        lambda _s, v: SimpleNamespace(available_ngwee=avail.get(v, 0)),
    )
    assert batching.list_vendors_with_released_balance(_Svc([])) == [VENDOR_1]


def test_discovery_query_is_ledger_derived_active_only_and_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scripts = _sql(monkeypatch, [])
    batching.list_vendors_with_released_balance(_Svc([]), min_ngwee=20_000, limit=7)
    (script,) = scripts
    assert "v.status = 'active'" in script
    assert "la.kind = 'vendor_payable'" in script
    assert "HAVING -sum(lp.amount_ngwee) >= 20000" in script
    assert "LIMIT 7" in script


def test_discovery_skips_blank_rows_and_preserves_ledger_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _sql(monkeypatch, ["", f"  {VENDOR_2} ", VENDOR_1])
    monkeypatch.setattr(
        batching, "compute_eligibility", lambda _s, _v: SimpleNamespace(available_ngwee=5)
    )
    assert batching.list_vendors_with_released_balance(_Svc([])) == [VENDOR_2, VENDOR_1]


def test_discovery_sql_failure_raises_instead_of_paying_nobody_silently(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _sql(monkeypatch, [], ok=False)
    with pytest.raises(LedgerError, match="payable vendor lookup failed"):
        batching.list_vendors_with_released_balance(_Svc([]))


@pytest.mark.anyio
async def test_batch_with_no_vendors_is_a_noop(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    _wire(monkeypatch, {}, {}, calls)
    _sql(monkeypatch, [])
    stats, results = await _run(_Svc([VENDOR_1]))
    assert (stats.vendors_scanned, stats.payouts_attempted, results, calls) == (0, 0, [], [])
