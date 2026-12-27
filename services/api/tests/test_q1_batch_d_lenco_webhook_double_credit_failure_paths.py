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


def _escrow_hold_rows(db: PgConn, order_id: str) -> list[str]:
    row = db.run(
        f"""
        SELECT idempotency_key FROM public.ledger_transactions
        WHERE order_id = '{order_id}'::uuid AND kind = 'escrow_hold'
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
def seeded_checkout(db: PgConn) -> tuple[str, str, str]:
    """(payment id, reference, order id). The ledger is append-only: a new order each time."""
    checkout_group_id = str(uuid.uuid4())
    order_id = str(uuid.uuid4())
    payment_id = str(uuid.uuid4())
    reference = f"ord-{payment_id[:8]}"
    seeded = db.run_script(
        f"""
        INSERT INTO public.checkout_groups (
          id, customer_id, idempotency_key, subtotal_ngwee, delivery_fee_ngwee,
          total_ngwee, status
        ) VALUES (
          '{checkout_group_id}', '{CUSTOMER_ID}', 'q1-d-{checkout_group_id}',
          {AMOUNT_NGWEE}, 0, {AMOUNT_NGWEE}, 'completed'
        );
        INSERT INTO public.orders (
          id, checkout_group_id, vendor_id, customer_id, status, fulfilment, cod,
          delivery_fee_ngwee
        ) VALUES (
          '{order_id}', '{checkout_group_id}', '{VENDOR_ID}', '{CUSTOMER_ID}',
          'placed', 'delivery', false, 0
        );
        INSERT INTO public.order_items (
          id, order_id, item_kind, qty, unit_price_ngwee, title_snapshot
        ) VALUES (
          '{uuid.uuid4()}', '{order_id}', 'product', 1, {AMOUNT_NGWEE}, 'SKU'
        );
        INSERT INTO public.payments (
          id, checkout_group_id, provider, rail, lenco_reference, amount_ngwee, status
        ) VALUES (
          '{payment_id}', '{checkout_group_id}', 'lenco', 'mtn', '{reference}',
          {AMOUNT_NGWEE}, 'ussd_pushed'
        );
        """
    )
    assert seeded.ok, seeded.error
    return payment_id, reference, order_id


def test_duplicate_apply_prepaid_is_idempotent_on_escrow_hold(
    db: PgConn, db_url_env: None, seeded_checkout: tuple[str, str, str]
) -> None:
    payment_id, reference, order_id = seeded_checkout
    obs = _observation(webhook_event_id="evt-dup-a", reference=reference)
    assert (
        _apply_success(db, payment_id=payment_id, reference=reference, observation_json=obs)
        == "applied"
    )
    assert (
        _apply_success(db, payment_id=payment_id, reference=reference, observation_json=obs)
        == "duplicate"
    )
    assert _escrow_hold_rows(db, order_id) == [escrow_hold_idempotency_key(order_id)]


def test_distinct_webhook_observation_ids_same_payment_single_hold(
    db: PgConn, db_url_env: None, seeded_checkout: tuple[str, str, str]
) -> None:
    payment_id, reference, order_id = seeded_checkout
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
    assert len(_escrow_hold_rows(db, order_id)) == 1


def test_repeated_success_observations_without_idempotency_would_double_credit(
    db: PgConn, db_url_env: None, seeded_checkout: tuple[str, str, str]
) -> None:
    """Documents the failure mode if escrow holds keyed only by webhook id, not order."""
    payment_id, reference, order_id = seeded_checkout
    obs_a = _observation(webhook_event_id="evt-hyp-1", reference=reference)
    obs_b = _observation(webhook_event_id="evt-hyp-2", reference=reference)
    _apply_success(db, payment_id=payment_id, reference=reference, observation_json=obs_a)
    _apply_success(db, payment_id=payment_id, reference=reference, observation_json=obs_b)

    holds = _escrow_hold_rows(db, order_id)
    assert len(holds) == 1
    assert holds[0] == escrow_hold_idempotency_key(order_id)
    # If this ever regressed to per-webhook keys, len(holds) would be > 1 (test fails).
    assert len({h for h in holds}) == 1
