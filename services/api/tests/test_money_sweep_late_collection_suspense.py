"""Money-path sweep: late/door collections book to suspense (never escrow), keyed by payment id.

Postgres-free: the ledger post, refund executor, candidate query and gate are faked.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any

import pytest
from app.errors import AppError
from app.services.ledger.templates import (
    TEMPLATE_REGISTRY,
    LedgerTemplate,
    door_payment_exception,
    late_collection_refund,
)
from app.services.refunds import late_collection as lc
from app.services.refunds.execute import RefundExecutionResult, RefundPhase

PAYMENT = "11111111-1111-1111-1111-111111111111"
ORDER = "22222222-2222-2222-2222-222222222222"
FORBIDDEN_KINDS = {"escrow", "vendor_payable", "cod_receivable", "commission"}


# --- ledger templates: suspense only ----------------------------------------


@pytest.mark.parametrize(
    "result",
    [door_payment_exception(received_ngwee=12_345), late_collection_refund(refund_ngwee=12_345)],
)
def test_suspense_templates_balance_and_never_touch_escrow_or_vendor(result: Any) -> None:
    kinds = {leg.account.kind for leg in result.legs}
    assert "door_payment_suspense" in kinds
    assert kinds == {"door_payment_suspense", "platform_cash"}
    assert not kinds & FORBIDDEN_KINDS
    assert sum(leg.amount_ngwee for leg in result.legs) == 0
    assert all(leg.account.vendor_id is None for leg in result.legs)


def test_exception_credits_suspense_and_refund_debits_it() -> None:
    exc = {
        leg.account.kind: leg.amount_ngwee
        for leg in door_payment_exception(received_ngwee=500).legs
    }
    ref = {
        leg.account.kind: leg.amount_ngwee for leg in late_collection_refund(refund_ngwee=500).legs
    }
    assert exc == {"platform_cash": 500, "door_payment_suspense": -500}
    assert ref == {"door_payment_suspense": 500, "platform_cash": -500}


@pytest.mark.parametrize("bad", [0, -1])
def test_suspense_templates_reject_non_positive_amounts(bad: int) -> None:
    with pytest.raises(ValueError):
        door_payment_exception(received_ngwee=bad)
    with pytest.raises(ValueError):
        late_collection_refund(refund_ngwee=bad)


def test_templates_registered() -> None:
    assert LedgerTemplate.DOOR_PAYMENT_EXCEPTION in TEMPLATE_REGISTRY
    assert LedgerTemplate.LATE_COLLECTION_REFUND in TEMPLATE_REGISTRY


# --- keys derive from the payment id ----------------------------------------


def test_keys_are_deterministic_and_per_payment() -> None:
    assert lc.late_collection_source_key(PAYMENT) == f"late-collection-{PAYMENT}"
    assert lc.late_collection_charge_key(PAYMENT) == f"late-collection-charge-{PAYMENT}"
    other = "33333333-3333-3333-3333-333333333333"
    assert lc.late_collection_source_key(other) != lc.late_collection_source_key(PAYMENT)
    # charge key never collides with the source key
    assert lc.late_collection_charge_key(PAYMENT) != lc.late_collection_source_key(PAYMENT)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1", True),
        ("true", True),
        (" YES ", True),
        ("on", True),
        ("0", False),
        ("", False),
        ("no", False),
    ],
)
def test_flag_parsing_defaults_off(
    monkeypatch: pytest.MonkeyPatch, value: str, expected: bool
) -> None:
    monkeypatch.setenv(lc.LATE_COLLECTION_AUTO_REFUND_ENV, value)
    assert lc.late_collection_auto_refund_enabled() is expected
    monkeypatch.delenv(lc.LATE_COLLECTION_AUTO_REFUND_ENV)
    assert lc.late_collection_auto_refund_enabled() is False


# --- refund_late_collection --------------------------------------------------


class _Svc:
    def __init__(self, refunds: list[dict[str, Any]] | None = None) -> None:
        self.refunds = refunds or []
        self.writes: list[tuple[str, str, Any]] = []

    @property
    def client(self) -> _Svc:
        return self

    def table(self, name: str) -> _Q:
        return _Q(self, name)


class _Q:
    def __init__(self, svc: _Svc, table: str) -> None:
        self.svc, self.table, self.op, self.payload = svc, table, "select", None

    def select(self, *_a: Any) -> _Q:
        return self

    def eq(self, *_a: Any) -> _Q:
        return self

    def update(self, payload: Any) -> _Q:
        self.op, self.payload = "update", payload
        return self

    def insert(self, payload: Any) -> _Q:
        self.op, self.payload = "insert", payload
        return self

    def execute(self) -> Any:
        if self.op == "select":
            return SimpleNamespace(data=self.svc.refunds)
        self.svc.writes.append((self.table, self.op, self.payload))
        return SimpleNamespace(data=[])


def _candidate(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "payment_id": PAYMENT,
        "reason": "order_cancelled",
        "amount_ngwee": 5_000,
        "rail": "mtn",
        "payer_phone": " 0961234567 ",
        "order_id": ORDER,
        "checkout_group_id": "g1",
        "order_ids": [ORDER],
        "order_released": False,
    }
    return {**base, **kw}


def _result(created: bool = True) -> RefundExecutionResult:
    return RefundExecutionResult(
        refund_id="r1",
        order_id=ORDER,
        lane=1,
        phase=RefundPhase.PRE_RELEASE,
        amount_ngwee=5_000,
        payout_id="p1",
        lenco_reference="rfd-x",
        ledger_transaction_ids=("t1",),
        breakdown={},
        created=created,
    )


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[dict[str, Any]]]:
    rec: dict[str, list[dict[str, Any]]] = {"post": [], "refund": [], "gate": []}
    monkeypatch.setattr(lc, "post_transaction", lambda **k: rec["post"].append(k))
    monkeypatch.setattr(lc, "ensure_refund_allowed", lambda *_a, **k: rec["gate"].append(k))

    def fake_refund(**k: Any) -> RefundExecutionResult:
        rec["refund"].append(k)
        return _result()

    monkeypatch.setattr(lc, "execute_refund", fake_refund)
    return rec


def test_refund_books_suspense_then_refunds_from_suspense_with_payment_keys(
    calls: dict[str, list[dict[str, Any]]],
) -> None:
    svc = _Svc()
    out = lc.refund_late_collection(svc, _candidate())  # type: ignore[arg-type]
    assert isinstance(out, RefundExecutionResult)
    post = calls["post"][0]
    assert post["template"] == LedgerTemplate.DOOR_PAYMENT_EXCEPTION
    assert post["idempotency_key"] == f"late-collection-charge-{PAYMENT}"
    assert post["received_ngwee"] == 5_000
    assert post["payment_id"] == PAYMENT
    ref = calls["refund"][0]
    assert ref["from_suspense"] is True
    assert ref["idempotency_key"] == f"late-collection-{PAYMENT}"
    assert ref["customer_momo"] == "0961234567"  # trimmed, paid back to the payer
    assert ref["item_ngwee_override"] == 5_000
    assert ref["delivery_fee_ngwee_override"] == 0
    assert ref["ignore_coupon_share"] is True
    assert ref["lane"] == 1
    # exception resolved + audited
    tables = [(t, op) for t, op, _ in svc.writes]
    assert ("payment_collection_exceptions", "update") in tables
    audit = next(p for t, _, p in svc.writes if t == "audit_log")
    assert audit["action"] == lc.AUDIT_ACTION
    assert audit["after"]["source_key"] == f"late-collection-{PAYMENT}"
    assert audit["after"]["checkout_group_order_ids"] == [ORDER]


def test_gate_runs_before_any_ledger_write(
    monkeypatch: pytest.MonkeyPatch, calls: dict[str, list[dict[str, Any]]]
) -> None:
    def blocked(*_a: Any, **_k: Any) -> None:
        raise AppError(code="payouts_disabled", message="off", http_status=503)

    monkeypatch.setattr(lc, "ensure_refund_allowed", blocked)
    with pytest.raises(AppError):
        lc.refund_late_collection(_Svc(), _candidate())  # type: ignore[arg-type]
    assert calls["post"] == []
    assert calls["refund"] == []


@pytest.mark.parametrize(
    ("override", "reason"),
    [
        ({"order_id": None}, "manual_review_no_order"),
        ({"order_id": ""}, "manual_review_no_order"),
        ({"order_released": True}, "manual_review_order_released"),
        ({"rail": "card"}, "manual_review_not_mobile_money"),
        ({"rail": None}, "manual_review_not_mobile_money"),
        ({"payer_phone": None}, "manual_review_no_payer_phone"),
        ({"payer_phone": "   "}, "manual_review_no_payer_phone"),
        ({"amount_ngwee": 0}, "manual_review_bad_amount"),
        ({"amount_ngwee": -5}, "manual_review_bad_amount"),
        ({"amount_ngwee": True}, "manual_review_bad_amount"),
        ({"amount_ngwee": "5000"}, "manual_review_bad_amount"),
    ],
)
def test_unsafe_candidates_go_to_manual_review_without_touching_money(
    calls: dict[str, list[dict[str, Any]]], override: dict[str, Any], reason: str
) -> None:
    assert lc.refund_late_collection(_Svc(), _candidate(**override)) == reason  # type: ignore[arg-type]
    assert calls["post"] == [] and calls["refund"] == [] and calls["gate"] == []


@pytest.mark.parametrize("rail", ["mtn", "airtel", "zamtel"])
def test_all_mobile_money_rails_allowed(calls: dict[str, list[dict[str, Any]]], rail: str) -> None:
    out = lc.refund_late_collection(_Svc(), _candidate(rail=rail))  # type: ignore[arg-type]
    assert isinstance(out, RefundExecutionResult)
    assert calls["refund"][0]["customer_rail"] == rail


def test_previous_failed_refund_is_never_retried_automatically(
    calls: dict[str, list[dict[str, Any]]],
) -> None:
    svc = _Svc(refunds=[{"id": "r0", "status": "failed"}])
    assert lc.refund_late_collection(svc, _candidate()) == "manual_review_previous_refund_failed"  # type: ignore[arg-type]
    assert calls["post"] == [] and calls["refund"] == []


@pytest.mark.parametrize(
    "status",
    ["pending", "processing", "awaiting_payout", "needs_destination", "manual_review", "completed"],
)
def test_active_or_done_refund_row_proceeds_idempotently(
    calls: dict[str, list[dict[str, Any]]], status: str
) -> None:
    svc = _Svc(refunds=[{"id": "r0", "status": status}])
    assert isinstance(lc.refund_late_collection(svc, _candidate()), RefundExecutionResult)  # type: ignore[arg-type]
    # same keys on replay, so the ledger/refund layers dedupe
    assert calls["post"][0]["idempotency_key"] == f"late-collection-charge-{PAYMENT}"
    assert calls["refund"][0]["idempotency_key"] == f"late-collection-{PAYMENT}"


# --- sweep -------------------------------------------------------------------


def test_sweep_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(lc.LATE_COLLECTION_AUTO_REFUND_ENV, raising=False)
    monkeypatch.setattr(
        lc, "_list_candidates", lambda _l: pytest.fail("must not query when disabled")
    )
    res = lc.sweep_late_collection_refunds(_Svc())  # type: ignore[arg-type]
    assert res.enabled is False and res.scanned == 0


def test_sweep_needs_payouts_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(lc.LATE_COLLECTION_AUTO_REFUND_ENV, "1")
    monkeypatch.delenv("PAYOUTS_ENABLED", raising=False)
    monkeypatch.setattr(lc, "payouts_enabled", lambda: False)
    monkeypatch.setattr(
        lc, "_list_candidates", lambda _l: pytest.fail("must not query when payouts off")
    )
    res = lc.sweep_late_collection_refunds(_Svc())  # type: ignore[arg-type]
    assert (res.enabled, res.payouts_enabled, res.scanned) == (True, False, 0)


def test_sweep_counts_each_outcome_and_survives_failures(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv(lc.LATE_COLLECTION_AUTO_REFUND_ENV, "true")
    monkeypatch.setattr(lc, "payouts_enabled", lambda: True)
    cands = [{"payment_id": f"p{i}"} for i in range(4)]
    monkeypatch.setattr(lc, "_list_candidates", lambda _l: cands)
    outcomes: list[Any] = [
        _result(created=True),
        _result(created=False),
        "manual_review_no_payer_phone",
        AppError(code="boom", message="x", http_status=500),
    ]

    def fake(_svc: Any, cand: dict[str, Any]) -> Any:
        out = outcomes[int(cand["payment_id"][1:])]
        if isinstance(out, Exception):
            raise out
        return out

    monkeypatch.setattr(lc, "refund_late_collection", fake)
    with caplog.at_level(logging.ERROR):
        res = lc.sweep_late_collection_refunds(_Svc())  # type: ignore[arg-type]
    assert (res.scanned, res.refunded, res.already_refunded, res.manual_review, res.failed) == (
        4,
        1,
        1,
        1,
        1,
    )
    alerts = {getattr(r, "alert", None) for r in caplog.records}
    assert {"late_collection_manual_review", "late_collection_refund_failed"} <= alerts


def test_candidate_query_failure_is_503_and_query_excludes_service_obligations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.db import SqlResult

    seen: list[str] = []

    def fake(script: str) -> SqlResult:
        seen.append(script)
        return SqlResult(ok=False, rows=[], error="down")

    monkeypatch.setattr(lc, "run_sql_script", fake)
    with pytest.raises(AppError) as exc:
        lc._list_candidates(10)
    assert exc.value.http_status == 503
    script = seen[0]
    assert "service_payment_obligations" in script
    assert "resolved_at IS NULL" in script
    assert "LIMIT 10" in script
    assert "'order_cancelled'" in script and "'payment_cancelled'" in script


def test_candidate_query_parses_json_rows_and_skips_non_objects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.db import SqlResult

    monkeypatch.setattr(
        lc,
        "run_sql_script",
        lambda _s: SqlResult(ok=True, rows=['{"payment_id": "p1"}', "[1,2]", '"x"']),
    )
    assert lc._list_candidates(5) == [{"payment_id": "p1"}]
