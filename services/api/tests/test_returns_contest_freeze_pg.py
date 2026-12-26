"""Real-Postgres checks: contesting a return never frees the shop's earnings (#1600)."""

from __future__ import annotations

import uuid

import pytest
from app.errors import AppError
from app.services.disputes import service as disputes_service
from app.services.payouts.return_freeze import reserved_payouts_exceed_unfrozen_balance
from app.services.returns import park
from tests.rls.conftest import PgConn
from tests.test_release import CUSTOMER_ID, ESCROW_ID, VENDOR_A, VENDOR_PAYABLE_ID
from tests.test_returns_hand_refund_pg import (  # noqa: F401  (fixtures)
    _cash_order,
    _db_url_env,
    _first_item,
    _frozen,
    _item,
    _race,
    _return,
    _scalar,
    _seed_release,
    db,
)


def _disputes(db: PgConn, order_id: str) -> str:  # noqa: F811
    return _scalar(
        db,
        "SELECT count(*) || '/' || coalesce(string_agg(status, ','), '') "
        f"FROM public.disputes WHERE order_id = '{order_id}';",
    )


def _contest(return_id: str, order_id: str) -> str:
    return park.contest_return(return_id=return_id, order_id=order_id, opener_id=CUSTOMER_ID)


def test_contesting_a_return_keeps_the_earnings_held(db: PgConn) -> None:  # noqa: F811
    order_id = _cash_order(db)
    _seed_release(db, order_id, 90_000)
    before = _frozen(db)
    ret = _return(db, _first_item(db, order_id), status="requested")
    assert _frozen(db) == before + 90_000

    dispute_id = _contest(ret, order_id)

    assert _scalar(db, f"SELECT status FROM public.returns WHERE id = '{ret}';") == "rejected"
    assert _disputes(db, order_id) == "1/open"
    assert _frozen(db) == before + 90_000
    for status in ("vendor_responded", "under_review"):
        assert db.run(f"UPDATE public.disputes SET status='{status}' WHERE id='{dispute_id}';").ok
        assert _frozen(db) == before + 90_000
    assert db.run(
        f"UPDATE public.disputes SET status='resolved_release' WHERE id='{dispute_id}';"
    ).ok
    assert _frozen(db) == before


def test_a_return_and_a_dispute_on_one_order_hold_it_once(db: PgConn) -> None:  # noqa: F811
    order_id = _cash_order(db)
    _seed_release(db, order_id, 90_000)
    before = _frozen(db)
    contested = _return(db, _first_item(db, order_id), status="requested")
    _return(db, _item(db, order_id), status="requested")
    _contest(contested, order_id)
    assert _frozen(db) == before + 90_000


def test_a_contest_that_cannot_open_its_dispute_leaves_the_return_open(
    db: PgConn,  # noqa: F811
) -> None:
    order_id = _cash_order(db)
    ret = _return(db, _first_item(db, order_id), status="requested")
    with pytest.raises(AppError) as exc:
        # An opener that does not exist breaks the dispute insert.
        park.contest_return(return_id=ret, order_id=order_id, opener_id=str(uuid.uuid4()))
    assert exc.value.code == "return_contest_unavailable"
    assert _scalar(db, f"SELECT status FROM public.returns WHERE id = '{ret}';") == "requested"
    assert _disputes(db, order_id) == "0/"


@pytest.mark.parametrize("status", ["approved", "awaiting_hand_refund", "completed", "rejected"])
def test_only_a_requested_return_can_be_contested(db: PgConn, status: str) -> None:  # noqa: F811
    order_id = _cash_order(db)
    ret = _return(db, _first_item(db, order_id), status=status)
    with pytest.raises(AppError) as exc:
        _contest(ret, order_id)
    assert exc.value.code == "return_transition_conflict"
    assert _scalar(db, f"SELECT status FROM public.returns WHERE id = '{ret}';") == status
    assert _disputes(db, order_id) == "0/"


@pytest.mark.parametrize("_round", range(4))
def test_accept_and_contest_racing_give_exactly_one_outcome(
    db: PgConn,  # noqa: F811
    _round: int,
) -> None:
    order_id = _cash_order(db)
    ret = _return(db, _first_item(db, order_id), status="requested")

    def accept() -> str:
        park.park_return_for_hand_refund(
            return_id=ret, order_id=order_id, wants_delivery=False, item_ngwee=100_000
        )
        return "accepted"

    results = _race(accept, lambda: _contest(ret, order_id))
    errors = [r for r in results if isinstance(r, AppError)]
    assert [e.code for e in errors] == ["return_transition_conflict"], results
    status = _scalar(db, f"SELECT status FROM public.returns WHERE id = '{ret}';")
    expected = "0/" if status == "awaiting_hand_refund" else "1/open"
    assert status in {"awaiting_hand_refund", "rejected"}
    assert _disputes(db, order_id) == expected


def _debit_shop(db: PgConn, order_id: str, amount: int) -> None:  # noqa: F811
    """Take money back off the shop's balance, as a hand refund or a clawback posts it."""
    txn = str(uuid.uuid4())
    result = db.run_script(
        "BEGIN; SET LOCAL session_replication_role = replica; "
        "INSERT INTO public.ledger_transactions (id, kind, order_id, idempotency_key) "
        f"VALUES ('{txn}', 'clawback', '{order_id}', 'debit-{txn}'); "
        "INSERT INTO public.ledger_postings (transaction_id, account_id, amount_ngwee) VALUES "
        f"('{txn}', '{VENDOR_PAYABLE_ID}', {amount}), ('{txn}', '{ESCROW_ID}', {-amount}); COMMIT;"
    )
    assert result.ok, result.error


def test_a_payout_reserved_before_the_return_waits_for_it(db: PgConn) -> None:  # noqa: F811
    # Other files in this CI step leave debits on the same shop; start well above them.
    _seed_release(db, _cash_order(db), 10_000_000)
    order_id = _cash_order(db)
    _seed_release(db, order_id, 90_000)
    released = int(
        _scalar(
            db,
            "SELECT greatest(0, -sum(lp.amount_ngwee)) FROM public.ledger_postings lp "
            "JOIN public.ledger_accounts la ON la.id = lp.account_id "
            f"WHERE la.kind = 'vendor_payable' AND la.vendor_id = '{VENDOR_A}';",
        )
    )
    amount = released - _frozen(db)
    assert amount >= 90_000
    payout = str(uuid.uuid4())
    assert db.run(
        "INSERT INTO public.payouts (id, vendor_id, amount_ngwee, rail, lenco_reference, status, "
        f"resolve_snapshot) VALUES ('{payout}', '{VENDOR_A}', {amount}, 'mtn', 'pay-{payout}', "
        '\'pending\', \'{"dispatch": {"state": "never_sent"}}\'::jsonb);'
    ).ok
    try:
        assert reserved_payouts_exceed_unfrozen_balance(VENDOR_A) is False
        ret = _return(db, _first_item(db, order_id), status="requested")
        assert reserved_payouts_exceed_unfrozen_balance(VENDOR_A) is True
        dispute_id = _contest(ret, order_id)
        assert reserved_payouts_exceed_unfrozen_balance(VENDOR_A) is True
        assert db.run(
            f"UPDATE public.disputes SET status='resolved_release' WHERE id='{dispute_id}';"
        ).ok
        assert reserved_payouts_exceed_unfrozen_balance(VENDOR_A) is False
        # The other outcome: the refund is recorded and the return closes. Nothing is held any
        # more, but the money has left the shop's balance, so the payout must still not go out.
        second = _return(db, _item(db, order_id), status="requested")
        _debit_shop(db, order_id, 90_000)
        assert db.run(f"UPDATE public.returns SET status='completed' WHERE id='{second}';").ok
        assert reserved_payouts_exceed_unfrozen_balance(VENDOR_A) is True
    finally:
        assert db.run(f"DELETE FROM public.payouts WHERE id = '{payout}';").ok


def test_the_freeze_recheck_refuses_a_bad_id_and_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.ledger.engine import LedgerError
    from app.services.payouts import return_freeze

    with pytest.raises(ValueError):
        reserved_payouts_exceed_unfrozen_balance("not-an-id")

    class _Down:
        ok = False
        rows: list[str] = []
        error = "down"

    monkeypatch.setattr(return_freeze, "run_sql_script", lambda _sql: _Down())
    with pytest.raises(LedgerError):
        reserved_payouts_exceed_unfrozen_balance(VENDOR_A)


def test_a_cash_release_counts_as_already_released(db: PgConn) -> None:  # noqa: F811
    order_id = _cash_order(db)
    assert db.run(
        "INSERT INTO public.ledger_transactions (kind, order_id, idempotency_key) "
        f"VALUES ('release_to_vendor', '{order_id}', 'cod-release-{order_id}');"
    ).ok
    with pytest.raises(AppError) as exc:
        disputes_service._refuse_refund_after_release(
            object(),  # type: ignore[arg-type]
            order_id=order_id,
            decision="resolved_refund",
        )
    assert exc.value.code == "dispute_release_already_posted"
