"""T35: prepaid settlement is idempotent on Postgres; stock claim does not double on replay.

Assertions exercise ``apply_prepaid_collection_success`` and ``claim_reservation`` only —
not the HTTP retry route. Complements the MoMo fail-then-success browser journey stub.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Generator

import pytest
from app.services.orders.audit import sql_literal
from app.services.payments.fulfillment import escrow_hold_idempotency_key
from app.services.stock.claim import claim_reservation
from tests.rls.conftest import (
    PgConn,
    apply_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)
from tests.test_reservations import (
    CUSTOMER_ID,
    VENDOR_ID,
    _insert_checkout_group,
    _insert_tracked_listing,
)

AMOUNT_NGWEE = 23_000


def _observation(*, webhook_event_id: str, reference: str) -> str:
    return json.dumps(
        {
            "reference": reference,
            "amount_ngwee": AMOUNT_NGWEE,
            "currency": "ZMW",
            "webhook_event_id": webhook_event_id,
            "source": "t35_momo_retry_db",
        }
    )


def _apply_success(db: PgConn, *, payment_id: str, observation_json: str) -> str:
    result = db.run(
        "SELECT public.apply_prepaid_collection_success("
        f"'{payment_id}'::uuid, '{CUSTOMER_ID}'::uuid, "
        f"'T35 MoMo retry settlement', {sql_literal(observation_json)}::jsonb);"
    )
    assert result.ok and result.rows, result.error
    return str(json.loads(result.rows[0])["result"])


def _stock_qty(db: PgConn, listing_id: str) -> int:
    row = db.run(f"SELECT stock_qty::text FROM public.vendor_listings WHERE id = '{listing_id}';")
    assert row.ok and row.rows
    return int(row.rows[0])


def _success_payment_count(db: PgConn, checkout_group_id: str) -> int:
    row = db.run(
        f"SELECT count(*)::text FROM public.payments "
        f"WHERE checkout_group_id = '{checkout_group_id}'::uuid AND status = 'success';"
    )
    assert row.ok and row.rows
    return int(row.rows[0])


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
def prepaid_retry_checkout(db: PgConn) -> tuple[str, str, str, str, str]:
    """(checkout_group_id, order_id, listing_id, failed_payment_id, success_payment_id)."""
    checkout_group_id = str(uuid.uuid4())
    order_id = str(uuid.uuid4())
    listing_id = str(uuid.uuid4())
    failed_payment_id = str(uuid.uuid4())
    success_payment_id = str(uuid.uuid4())
    order_item_id = str(uuid.uuid4())
    failed_reference = f"pay-{failed_payment_id[:8]}"
    success_reference = f"pay-{success_payment_id[:8]}"

    _insert_tracked_listing(db, listing_id=listing_id, stock_qty=5)
    _insert_checkout_group(db, checkout_group_id)
    claimed = claim_reservation(
        listing_id=listing_id,
        checkout_group_id=checkout_group_id,
        qty=1,
        ttl_minutes=15,
    )
    assert claimed.claimed
    assert _stock_qty(db, listing_id) == 4

    seeded = db.run_script(
        f"""
        UPDATE public.checkout_groups
        SET subtotal_ngwee = {AMOUNT_NGWEE},
            delivery_fee_ngwee = 0,
            total_ngwee = {AMOUNT_NGWEE},
            status = 'pending'
        WHERE id = '{checkout_group_id}';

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
          '{order_item_id}', '{order_id}', 'product', 1,
          {AMOUNT_NGWEE}, 'T35 retry lamp'
        );
        INSERT INTO public.order_item_products (order_item_id, listing_id, product_id)
        VALUES ('{order_item_id}', '{listing_id}', NULL);
        INSERT INTO public.payments (
          id, checkout_group_id, provider, rail, lenco_reference, amount_ngwee, status
        ) VALUES
          (
            '{failed_payment_id}', '{checkout_group_id}', 'lenco', 'mtn',
            '{failed_reference}', {AMOUNT_NGWEE}, 'failed'
          ),
          (
            '{success_payment_id}', '{checkout_group_id}', 'lenco', 'mtn',
            '{success_reference}', {AMOUNT_NGWEE}, 'ussd_pushed'
          );
        """
    )
    assert seeded.ok, seeded.error
    return checkout_group_id, order_id, listing_id, success_payment_id, success_reference


def test_failed_then_success_payment_settles_once_and_stock_claim_is_single(
    db: PgConn,
    db_url_env: None,
    prepaid_retry_checkout: tuple[str, str, str, str, str],
) -> None:
    checkout_group_id, order_id, listing_id, success_payment_id, success_reference = (
        prepaid_retry_checkout
    )

    replay = claim_reservation(
      listing_id=listing_id,
      checkout_group_id=checkout_group_id,
      qty=1,
      ttl_minutes=15,
  )
    assert replay.claimed
    assert _stock_qty(db, listing_id) == 4

    observation = _observation(webhook_event_id="evt-t35-success", reference=success_reference)
    assert (
        _apply_success(db, payment_id=success_payment_id, observation_json=observation)
        == "applied"
    )
    assert (
        _apply_success(db, payment_id=success_payment_id, observation_json=observation)
        == "duplicate"
    )
    assert _success_payment_count(db, checkout_group_id) == 1

    hold_row = db.run(
        f"""
        SELECT idempotency_key FROM public.ledger_transactions
        WHERE order_id = '{order_id}'::uuid AND kind = 'escrow_hold';
        """
    )
    assert hold_row.ok and hold_row.rows
    assert hold_row.rows == [escrow_hold_idempotency_key(order_id)]

    assert _stock_qty(db, listing_id) == 4