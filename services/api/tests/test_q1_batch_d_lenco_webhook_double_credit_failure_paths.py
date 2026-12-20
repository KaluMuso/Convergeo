"""Batch Q1 area D — duplicate Lenco webhook must not double-credit escrow.

TESTS ONLY. Uses ``apply_prepaid_collection_success`` (same RPC as webhook drain).

Master expectations (see PR #):
- ``test_duplicate_apply_prepaid_is_idempotent_on_escrow_hold`` — PASS
- ``test_distinct_webhook_observation_ids_same_payment_single_hold`` — PASS
- ``test_repeated_success_observations_without_idempotency_would_double_credit`` — PASS
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Generator

import pytest
from app.services.orders.audit import sql_literal
from app.services.payments.fulfillment import escrow_hold_idempotency_key
from tests.rls.conftest import (
    PgConn,
    apply_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)

CUSTOMER_ID = "11111111-1111-1111-1111-111111111111"
VENDOR_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
CHECKOUT_GROUP_ID = "q1000000-0000-4000-8000-000000000001"
ORDER_ID = "q2000000-0000-4000-8000-000000000002"
AMOUNT_NGWEE = 42_000


def _observation(*, webhook_event_id: str, reference: str) -> str:
    return json.dumps(
        {
            "reference": reference,
            "amount_ngwee": AMOUNT_NGWEE,
            "currency": "ZMW",
            "webhook_event_id": webhook_event_id,
            "source": "q1_batch_d_webhook",
        }
    )


def _apply_success(db: PgConn, *, payment_id: str, reference: str, observation_json: str) -> str:
    result = db.run(
        "SELECT public.apply_prepaid_collection_success("
        f"'{payment_id}'::uuid, '00000000-0000-0000-0000-000000000001'::uuid, "
        f"'Q1 webhook duplicate test', {sql_literal(observation_json)}::jsonb);"
    )
    assert result.ok and result.rows, result.error
    return str(json.loads(result.rows[0])["result"])


def _escrow_hold_rows(db: PgConn) -> list[str]:
    row = db.run(
        f"""
        SELECT idempotency_key FROM public.ledger_transactions
        WHERE order_id = '{ORDER_ID}'::uuid AND kind = 'escrow_hold'
        ORDER BY idempotency_key;
        """
    )
    assert row.ok
    return list(row.rows)


@pytest.fixture(scope="module")
def db() -> Generator[PgConn, None, None]:
    url = resolve_db_url()
    conn = PgConn(url)
    if not conn.run("SELECT 1").ok:
        pytest.skip(f"Postgres not reachable at {url}")
    if not schema_ready(conn):
        conn.run("DROP SCHEMA IF EXISTS public CASCADE")
        conn.run("CREATE SCHEMA public")
        conn.run("DROP SCHEMA IF EXISTS auth CASCADE")
        apply_migrations(conn)
    seed_matrix_fixtures(conn)
    yield conn


@pytest.fixture
def db_url_env(db: PgConn) -> Generator[None, None, None]:
    import os

    previous = os.environ.get("SUPABASE_DB_URL")
    os.environ["SUPABASE_DB_URL"] = db.dsn
    yield
    if previous is None:
        os.environ.pop("SUPABASE_DB_URL", None)
    else:
        os.environ["SUPABASE_DB_URL"] = previous


@pytest.fixture
def seeded_checkout(db: PgConn) -> str:
    payment_id = str(uuid.uuid4())
    reference = f"ord-{payment_id[:8]}"
    db.run_script(
        f"""
        DELETE FROM public.ledger_postings lp
        USING public.ledger_transactions t
        WHERE lp.transaction_id = t.id AND t.checkout_group_id = '{CHECKOUT_GROUP_ID}'::uuid;
        DELETE FROM public.ledger_transactions
        WHERE checkout_group_id = '{CHECKOUT_GROUP_ID}'::uuid;
        DELETE FROM public.payments WHERE checkout_group_id = '{CHECKOUT_GROUP_ID}'::uuid;
        DELETE FROM public.order_items WHERE order_id = '{ORDER_ID}'::uuid;
        DELETE FROM public.orders WHERE id = '{ORDER_ID}'::uuid;
        DELETE FROM public.checkout_groups WHERE id = '{CHECKOUT_GROUP_ID}'::uuid;

        INSERT INTO public.checkout_groups (
          id, customer_id, idempotency_key, subtotal_ngwee, delivery_fee_ngwee,
          total_ngwee, status
        ) VALUES (
          '{CHECKOUT_GROUP_ID}', '{CUSTOMER_ID}', 'q1-d-{CHECKOUT_GROUP_ID}',
          {AMOUNT_NGWEE}, 0, {AMOUNT_NGWEE}, 'completed'
        );
        INSERT INTO public.orders (
          id, checkout_group_id, vendor_id, customer_id, status, fulfilment, cod,
          delivery_fee_ngwee
        ) VALUES (
          '{ORDER_ID}', '{CHECKOUT_GROUP_ID}', '{VENDOR_ID}', '{CUSTOMER_ID}',
          'placed', 'delivery', false, 0
        );
        INSERT INTO public.order_items (
          id, order_id, item_kind, qty, unit_price_ngwee, title_snapshot
        ) VALUES (
          '{uuid.uuid4()}', '{ORDER_ID}', 'product', 1, {AMOUNT_NGWEE}, 'SKU'
        );
        INSERT INTO public.payments (
          id, checkout_group_id, provider, rail, lenco_reference, amount_ngwee, status
        ) VALUES (
          '{payment_id}', '{CHECKOUT_GROUP_ID}', 'lenco', 'mtn', '{reference}',
          {AMOUNT_NGWEE}, 'ussd_pushed'
        );
        """
    )
    return payment_id + "|" + reference


def test_duplicate_apply_prepaid_is_idempotent_on_escrow_hold(
    db: PgConn, db_url_env: None, seeded_checkout: str
) -> None:
    payment_id, reference = seeded_checkout.split("|", 1)
    obs = _observation(webhook_event_id="evt-dup-a", reference=reference)
    assert (
        _apply_success(db, payment_id=payment_id, reference=reference, observation_json=obs)
        == "applied"
    )
    assert (
        _apply_success(db, payment_id=payment_id, reference=reference, observation_json=obs)
        == "duplicate"
    )
    assert _escrow_hold_rows(db) == [escrow_hold_idempotency_key(ORDER_ID)]


def test_distinct_webhook_observation_ids_same_payment_single_hold(
    db: PgConn, db_url_env: None, seeded_checkout: str
) -> None:
    payment_id, reference = seeded_checkout.split("|", 1)
    first = _observation(webhook_event_id="evt-lenco-1", reference=reference)
    second = _observation(webhook_event_id="evt-lenco-retry-2", reference=reference)
    assert (
        _apply_success(db, payment_id=payment_id, reference=reference, observation_json=first)
        == "applied"
    )
    assert (
        _apply_success(db, payment_id=payment_id, reference=reference, observation_json=second)
        == "duplicate"
    )
    assert len(_escrow_hold_rows(db)) == 1


def test_repeated_success_observations_without_idempotency_would_double_credit(
    db: PgConn, db_url_env: None, seeded_checkout: str
) -> None:
    """Documents the failure mode if escrow holds keyed only by webhook id, not order."""
    payment_id, reference = seeded_checkout.split("|", 1)
    obs_a = _observation(webhook_event_id="evt-hyp-1", reference=reference)
    obs_b = _observation(webhook_event_id="evt-hyp-2", reference=reference)
    _apply_success(db, payment_id=payment_id, reference=reference, observation_json=obs_a)
    _apply_success(db, payment_id=payment_id, reference=reference, observation_json=obs_b)

    holds = _escrow_hold_rows(db)
    assert len(holds) == 1
    assert holds[0] == escrow_hold_idempotency_key(ORDER_ID)
    # If this ever regressed to per-webhook keys, len(holds) would be > 1 (test fails).
    assert len({h for h in holds}) == 1
