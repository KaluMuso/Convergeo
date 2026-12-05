"""Money-path sweep: ledger engine + payout escrow-hold failure paths (Postgres-free).

``run_sql_script`` is the only DB seam; every test replaces it with a scripted fake.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from app.errors import AppError
from app.services.db import SqlResult
from app.services.ledger import engine
from app.services.ledger.templates import AccountRef, LedgerTemplate, PostingLeg
from app.services.payouts import hold as hold_mod

VENDOR = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
ACCT_A = "c1000000-0000-0000-0000-000000000001"
ACCT_B = "c2000000-0000-0000-0000-000000000002"
TXN = "d0000000-0000-0000-0000-000000000009"


def _script(monkeypatch: pytest.MonkeyPatch, module: object, results: list[SqlResult]) -> list[str]:
    seen: list[str] = []
    queue = list(results)

    def fake(script: str) -> SqlResult:
        seen.append(script)
        return queue.pop(0) if queue else SqlResult(ok=True, rows=[])

    monkeypatch.setattr(module, "run_sql_script", fake)
    return seen


# --- balance guard ---------------------------------------------------------


def test_assert_postings_balanced_rejects_non_zero_sum() -> None:
    legs = (PostingLeg(AccountRef("platform_cash"), 100), PostingLeg(AccountRef("escrow"), -99))
    with pytest.raises(engine.LedgerImbalanceError, match="got 1 ngwee"):
        engine.assert_postings_balanced(legs)


def test_assert_postings_balanced_accepts_zero_sum() -> None:
    engine.assert_postings_balanced(
        (PostingLeg(AccountRef("platform_cash"), 5), PostingLeg(AccountRef("escrow"), -5))
    )


def test_sql_uuid_rejects_injection_and_garbage() -> None:
    with pytest.raises(ValueError):
        engine._sql_uuid("x'; DROP TABLE ledger_postings;--", "account_id")
    assert engine._sql_nullable_uuid(None, "x") == "NULL"
    assert engine._sql_nullable_uuid(ACCT_A, "x") == f"'{ACCT_A}'::uuid"


# --- account resolution ----------------------------------------------------


def test_resolve_account_id_platform_account(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _script(monkeypatch, engine, [SqlResult(ok=True, rows=[ACCT_A])])
    assert engine.resolve_account_id(AccountRef("escrow")) == ACCT_A
    assert "vendor_id IS NULL" in seen[0]


def test_resolve_account_id_vendor_account_scopes_to_vendor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = _script(monkeypatch, engine, [SqlResult(ok=True, rows=[ACCT_B])])
    assert engine.resolve_account_id(AccountRef("vendor_payable", VENDOR)) == ACCT_B
    assert f"vendor_id = '{VENDOR}'::uuid" in seen[0]


def test_resolve_account_id_missing_account(monkeypatch: pytest.MonkeyPatch) -> None:
    _script(monkeypatch, engine, [SqlResult(ok=True, rows=[])])
    with pytest.raises(engine.LedgerAccountNotFoundError):
        engine.resolve_account_id(AccountRef("escrow"))


def test_resolve_account_id_sql_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    _script(monkeypatch, engine, [SqlResult(ok=False, rows=[], error="boom")])
    with pytest.raises(engine.LedgerError, match="account lookup failed"):
        engine.resolve_account_id(AccountRef("escrow"))


def test_resolve_posting_account_ids_refuses_imbalance_before_any_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = _script(monkeypatch, engine, [])
    with pytest.raises(engine.LedgerImbalanceError):
        engine.resolve_posting_account_ids((PostingLeg(AccountRef("escrow"), -1),))
    assert seen == []


# --- balance + ensure accounts --------------------------------------------


def test_account_balance_ngwee_parses_sum(monkeypatch: pytest.MonkeyPatch) -> None:
    _script(monkeypatch, engine, [SqlResult(ok=True, rows=["-12345"])])
    assert engine.account_balance_ngwee(ACCT_A) == -12345


@pytest.mark.parametrize(
    "result", [SqlResult(ok=False, rows=[], error="x"), SqlResult(ok=True, rows=[])]
)
def test_account_balance_ngwee_fails_loud(
    monkeypatch: pytest.MonkeyPatch, result: SqlResult
) -> None:
    _script(monkeypatch, engine, [result])
    with pytest.raises(engine.LedgerError):
        engine.account_balance_ngwee(ACCT_A)


def test_ensure_vendor_ledger_accounts_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    _script(monkeypatch, engine, [SqlResult(ok=True, rows=["2"])])
    assert engine.ensure_vendor_ledger_accounts(VENDOR) == 2
    _script(monkeypatch, engine, [SqlResult(ok=False, rows=[], error="rpc")])
    with pytest.raises(engine.LedgerError, match="failed"):
        engine.ensure_vendor_ledger_accounts(VENDOR)
    _script(monkeypatch, engine, [SqlResult(ok=True, rows=[])])
    with pytest.raises(engine.LedgerError, match="no row"):
        engine.ensure_vendor_ledger_accounts(VENDOR)
    _script(monkeypatch, engine, [SqlResult(ok=True, rows=["abc"])])
    with pytest.raises(engine.LedgerError, match="non-integer"):
        engine.ensure_vendor_ledger_accounts(VENDOR)
    with pytest.raises(ValueError):
        engine.ensure_vendor_ledger_accounts("not-a-uuid")


# --- post_transaction ------------------------------------------------------


def test_post_transaction_rejects_blank_idempotency_key() -> None:
    with pytest.raises(ValueError, match="idempotency_key"):
        engine.post_transaction(
            idempotency_key="   ", template=LedgerTemplate.CHARGE_RECEIVED, gross_ngwee=100
        )


def test_post_transaction_existing_key_returns_without_posting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = _script(
        monkeypatch,
        engine,
        [SqlResult(ok=True, rows=[TXN]), SqlResult(ok=True, rows=["charge_received"])],
    )
    posted = engine.post_transaction(
        idempotency_key=" k1 ", template=LedgerTemplate.CHARGE_RECEIVED, gross_ngwee=100
    )
    assert posted.created is False
    assert posted.id == TXN
    assert posted.idempotency_key == "k1"
    assert not any("INSERT INTO public.ledger_transactions" in s for s in seen)


def test_post_transaction_idempotent_kind_falls_back_to_template(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _script(
        monkeypatch,
        engine,
        [SqlResult(ok=True, rows=[TXN]), SqlResult(ok=False, rows=[], error="x")],
    )
    posted = engine.post_transaction(
        idempotency_key="k", template=LedgerTemplate.CHARGE_RECEIVED, gross_ngwee=100
    )
    assert posted.kind == "charge_received"


def test_post_transaction_idempotency_lookup_failure_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _script(monkeypatch, engine, [SqlResult(ok=False, rows=[], error="down")])
    with pytest.raises(engine.LedgerError, match="idempotency lookup failed"):
        engine.post_transaction(
            idempotency_key="k", template=LedgerTemplate.CHARGE_RECEIVED, gross_ngwee=100
        )


def test_post_transaction_new_posts_balanced_legs_with_hooks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = _script(
        monkeypatch,
        engine,
        [
            SqlResult(ok=True, rows=[]),  # no existing key
            SqlResult(ok=True, rows=[ACCT_A]),  # platform_cash
            SqlResult(ok=True, rows=[ACCT_B]),  # escrow
            SqlResult(ok=True, rows=[TXN]),  # insert
        ],
    )
    posted = engine.post_transaction(
        idempotency_key="pay-1",
        template=LedgerTemplate.CHARGE_RECEIVED,
        precondition_sql="/*PRE*/",
        followup_sql="/*POST*/",
        gross_ngwee=2_000,
    )
    assert posted.created is True
    assert posted.id == TXN
    script = seen[-1]
    assert script.index("/*PRE*/") < script.index("INSERT INTO public.ledger_transactions")
    assert script.index("/*POST*/") > script.index("INSERT INTO public.ledger_postings")
    assert f"('{ACCT_A}'::uuid, 2000)" in script
    assert f"('{ACCT_B}'::uuid, -2000)" in script


def test_post_transaction_insert_failure_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    _script(
        monkeypatch,
        engine,
        [
            SqlResult(ok=True, rows=[]),
            SqlResult(ok=True, rows=[ACCT_A]),
            SqlResult(ok=True, rows=[ACCT_B]),
            SqlResult(ok=False, rows=[], error="deadlock"),
        ],
    )
    with pytest.raises(engine.LedgerError, match="ledger post failed"):
        engine.post_transaction(
            idempotency_key="k", template=LedgerTemplate.CHARGE_RECEIVED, gross_ngwee=100
        )


def test_post_transaction_race_lost_returns_existing(monkeypatch: pytest.MonkeyPatch) -> None:
    _script(
        monkeypatch,
        engine,
        [
            SqlResult(ok=True, rows=[]),
            SqlResult(ok=True, rows=[ACCT_A]),
            SqlResult(ok=True, rows=[ACCT_B]),
            SqlResult(ok=True, rows=[]),  # ON CONFLICT DO NOTHING -> no row
            SqlResult(ok=True, rows=[TXN]),  # re-fetch
            SqlResult(ok=True, rows=["charge_received"]),
        ],
    )
    posted = engine.post_transaction(
        idempotency_key="k", template=LedgerTemplate.CHARGE_RECEIVED, gross_ngwee=100
    )
    assert (posted.created, posted.id) == (False, TXN)


def test_post_transaction_race_lost_but_row_vanished(monkeypatch: pytest.MonkeyPatch) -> None:
    _script(
        monkeypatch,
        engine,
        [
            SqlResult(ok=True, rows=[]),
            SqlResult(ok=True, rows=[ACCT_A]),
            SqlResult(ok=True, rows=[ACCT_B]),
            SqlResult(ok=True, rows=[]),
            SqlResult(ok=True, rows=[]),
        ],
    )
    with pytest.raises(engine.LedgerError, match="not found"):
        engine.post_transaction(
            idempotency_key="k", template=LedgerTemplate.CHARGE_RECEIVED, gross_ngwee=100
        )


def test_post_transaction_missing_vendor_account_aborts_before_insert(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = _script(
        monkeypatch,
        engine,
        [
            SqlResult(ok=True, rows=[]),
            SqlResult(ok=True, rows=[ACCT_A]),
            SqlResult(ok=True, rows=[]),
        ],
    )
    with pytest.raises(engine.LedgerAccountNotFoundError):
        engine.post_transaction(
            idempotency_key="k",
            template=LedgerTemplate.RELEASE_TO_VENDOR,
            net_ngwee=9_500,
            vendor_id=VENDOR,
        )
    assert not any("BEGIN;" in s for s in seen)


# --- payout escrow hold ----------------------------------------------------


def test_hold_rejects_non_uuid_vendor() -> None:
    with pytest.raises(ValueError):
        hold_mod.assert_escrow_minimum_hold_elapsed("1; DROP TABLE orders")


def test_hold_sql_failure_is_500(monkeypatch: pytest.MonkeyPatch) -> None:
    _script(monkeypatch, hold_mod, [SqlResult(ok=False, rows=[], error="x")])
    with pytest.raises(AppError) as exc:
        hold_mod.assert_escrow_minimum_hold_elapsed(VENDOR)
    assert exc.value.http_status == 500


@pytest.mark.parametrize("rows", [[], [None], [""]])
def test_hold_no_unreleased_escrow_allows_payout(
    monkeypatch: pytest.MonkeyPatch, rows: list[str | None]
) -> None:
    _script(monkeypatch, hold_mod, [SqlResult(ok=True, rows=rows)])  # type: ignore[arg-type]
    hold_mod.assert_escrow_minimum_hold_elapsed(VENDOR)


def test_hold_fresh_collection_blocks_with_409(monkeypatch: pytest.MonkeyPatch) -> None:
    fresh = (datetime.now(UTC) - timedelta(hours=47)).isoformat()
    _script(monkeypatch, hold_mod, [SqlResult(ok=True, rows=[fresh])])
    with pytest.raises(hold_mod.EscrowHoldNotElapsedError) as exc:
        hold_mod.assert_escrow_minimum_hold_elapsed(VENDOR)
    assert exc.value.http_status == 409
    assert exc.value.details["min_hold_hours"] == 48


def test_hold_elapsed_allows_payout(monkeypatch: pytest.MonkeyPatch) -> None:
    old = (datetime.now(UTC) - timedelta(hours=49)).isoformat()
    _script(monkeypatch, hold_mod, [SqlResult(ok=True, rows=[old])])
    hold_mod.assert_escrow_minimum_hold_elapsed(VENDOR)


def test_hold_naive_timestamp_is_treated_as_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    naive = (datetime.now(UTC) - timedelta(hours=1)).replace(tzinfo=None).isoformat()
    _script(monkeypatch, hold_mod, [SqlResult(ok=True, rows=[naive])])
    with pytest.raises(hold_mod.EscrowHoldNotElapsedError):
        hold_mod.assert_escrow_minimum_hold_elapsed(VENDOR)


def test_hold_zulu_suffix_parses(monkeypatch: pytest.MonkeyPatch) -> None:
    fresh = (datetime.now(UTC) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    _script(monkeypatch, hold_mod, [SqlResult(ok=True, rows=[fresh])])
    with pytest.raises(hold_mod.EscrowHoldNotElapsedError):
        hold_mod.assert_escrow_minimum_hold_elapsed(VENDOR)


def test_hold_unparseable_timestamp_fails_open(monkeypatch: pytest.MonkeyPatch) -> None:
    """Documents current behaviour: a garbled timestamp lets the payout through."""
    _script(monkeypatch, hold_mod, [SqlResult(ok=True, rows=["not-a-date"])])
    hold_mod.assert_escrow_minimum_hold_elapsed(VENDOR)
