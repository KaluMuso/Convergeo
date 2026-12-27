"""Batch Q1 area B — event cancel → refund jobs; no vendor release after refund.

TESTS ONLY. Postgres module tests.

Master expectations (see PR #):
- ``test_organiser_cancel_sweep_queues_refund_job_without_release`` — PASS
- ``test_event_release_blocked_after_refund_ledger_posted`` — PASS
- ``test_cancelled_event_refund_job_never_exceeds_held_escrow`` — PASS
"""

from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from app.services.escrow.event_release import evaluate_event_release, full_release_key
from app.services.ledger.engine import post_transaction
from app.services.ledger.templates import LedgerTemplate
from app.services.tickets.purchase import add_ticket_to_checkout, issue_tickets_for_paid_order
from tests.rls.conftest import (
    PgConn,
    apply_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)
from tests.test_event_release import (
    UNIT_PRICE_NGWEE,
    VENDOR_A,
    _full_release_due,
    _insert_event,
    _insert_instance,
    _insert_ticket_order,
    _insert_ticket_type,
    _txn_count,
    seed_ledger_accounts,
)
from tests.test_order_creation import _PgClient
from tests.test_q1_batch_a_ticket_escrow_release_failure_paths import _db_apply_prepaid_success
from tests.test_ticket_purchase import (
    CUSTOMER_A,
    _paid_checkout_fixture,
)


class _ServiceWrapper:
    def __init__(self, client: Any = None) -> None:
        self.client = client


_SERVICE = _ServiceWrapper()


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
    seed_ledger_accounts(conn)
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


def test_organiser_cancel_sweep_queues_refund_job_without_release(
    db: PgConn, db_url_env: None
) -> None:
    event_id = str(uuid.uuid4())
    instance_id = str(uuid.uuid4())
    type_id = str(uuid.uuid4())
    order_id = str(uuid.uuid4())
    starts_at = datetime(2027, 4, 1, 12, 0, tzinfo=UTC)
    purchased_at = starts_at - timedelta(days=4)

    _insert_event(db, event_id=event_id, organiser_vendor_id=VENDOR_A, status="cancelled")
    _insert_instance(db, instance_id=instance_id, event_id=event_id, starts_at=starts_at)
    _insert_ticket_type(db, type_id=type_id, event_id=event_id)
    _insert_ticket_order(
        db,
        order_id=order_id,
        group_id=str(uuid.uuid4()),
        item_id=str(uuid.uuid4()),
        instance_id=instance_id,
        ticket_type_id=type_id,
        created_at=purchased_at,
        fund_escrow=True,
    )

    result = evaluate_event_release(_SERVICE, order_id, now=_full_release_due(starts_at))
    assert result.outcome == "blocked_cancelled"
    assert _txn_count(db, full_release_key(order_id)) == 0

    jobs = db.run(
        "SELECT status::text || '|' || amount_ngwee::text FROM public.event_refund_jobs "
        f"WHERE order_id = '{order_id}';"
    )
    assert jobs.ok and jobs.rows == [f"queued|{UNIT_PRICE_NGWEE}"]


def test_event_release_blocked_after_refund_ledger_posted(db: PgConn, db_url_env: None) -> None:
    event_id = str(uuid.uuid4())
    instance_id = str(uuid.uuid4())
    type_id = str(uuid.uuid4())
    order_id = str(uuid.uuid4())
    starts_at = datetime(2027, 5, 1, 12, 0, tzinfo=UTC)

    _insert_event(db, event_id=event_id, organiser_vendor_id=VENDOR_A)
    _insert_instance(db, instance_id=instance_id, event_id=event_id, starts_at=starts_at)
    _insert_ticket_type(db, type_id=type_id, event_id=event_id)
    _insert_ticket_order(
        db,
        order_id=order_id,
        group_id=str(uuid.uuid4()),
        item_id=str(uuid.uuid4()),
        instance_id=instance_id,
        ticket_type_id=type_id,
        created_at=starts_at - timedelta(days=10),
        fund_escrow=True,
    )

    post_transaction(
        idempotency_key=f"q1-refund-{order_id}",
        template=LedgerTemplate.REFUND_LANE1,
        order_id=order_id,
        refund_ngwee=UNIT_PRICE_NGWEE,
    )

    release = evaluate_event_release(_SERVICE, order_id, now=_full_release_due(starts_at))
    assert release.outcome != "released"
    assert _txn_count(db, full_release_key(order_id)) == 0


def test_cancelled_event_refund_job_never_exceeds_held_escrow(db: PgConn, db_url_env: None) -> None:
    """After organiser cancel, refund job amount must be covered by the held escrow."""
    service = _ServiceWrapper(_PgClient(db))
    fixture = _paid_checkout_fixture(db)
    checkout = add_ticket_to_checkout(
        service,
        customer_id=CUSTOMER_A,
        instance_id=fixture["instance_id"],
        ticket_type_id=fixture["ticket_type_id"],
        qty=1,
    )
    payment_id = str(uuid.uuid4())
    reference = f"pay-{payment_id[:8]}"
    inserted = db.run(
        f"""
        INSERT INTO public.payments (
          id, checkout_group_id, provider, rail, lenco_reference, amount_ngwee, status
        ) VALUES (
          '{payment_id}', '{checkout.checkout_group_id}', 'lenco', 'mtn',
          '{reference}', {checkout.subtotal_ngwee}, 'ussd_pushed'
        );
        """
    )
    assert inserted.ok, inserted.error
    settled = _db_apply_prepaid_success(
        db, payment_id=payment_id, reference=reference, amount_ngwee=checkout.subtotal_ngwee
    )
    assert settled == "applied"
    issue_tickets_for_paid_order(service, checkout.order_id)
    # Cancel only after purchase + issuance: add_ticket_to_checkout rejects unpublished events.
    db.run(f"UPDATE public.events SET status = 'cancelled' WHERE id = '{fixture['event_id']}';")

    evaluate_event_release(_SERVICE, checkout.order_id, now=datetime.now(UTC))
    jobs = db.run(
        f"SELECT amount_ngwee::text FROM public.event_refund_jobs "
        f"WHERE order_id = '{checkout.order_id}';"
    )
    status = db.run(
        f"SELECT status::text FROM public.event_refund_jobs WHERE order_id = '{checkout.order_id}';"
    )
    assert jobs.ok and jobs.rows and status.ok and status.rows
    held = db.run(
        f"""
        SELECT coalesce(sum(lp.amount_ngwee), 0)::text
        FROM public.ledger_postings lp
        JOIN public.ledger_transactions lt ON lt.id = lp.transaction_id
        JOIN public.ledger_accounts la ON la.id = lp.account_id
        WHERE lt.order_id = '{checkout.order_id}'::uuid AND la.kind = 'escrow';
        """
    )
    assert held.ok and held.rows
    escrow_ngwee = int(held.rows[0])
    job_amount = int(jobs.rows[0])
    assert job_amount == checkout.subtotal_ngwee
    # Escrow is a liability: money held for buyers is a negative balance.
    assert job_amount <= -escrow_ngwee
    assert status.rows[0] == "queued"
