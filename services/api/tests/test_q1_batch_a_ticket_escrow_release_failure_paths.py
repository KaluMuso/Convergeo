"""Batch Q1 area A — ticket purchase → escrow → release only after event end.

TESTS ONLY (no production changes). Postgres module tests; skipped when no DB/psql.

Master expectations (see PR # for CI rerun):
- ``test_ticket_spine_escrow_hold_then_release_only_after_settlement_end`` — PASS
- ``test_vendor_release_rejected_mid_event`` — PASS
- ``test_ticket_order_without_settled_funds_never_releases`` — PASS
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from app.services.escrow.event_release import (
    FULL_RELEASE_DELAY_HOURS,
    evaluate_event_release,
    full_release_key,
)
from app.services.events.timing import instance_settlement_end
from app.services.orders.audit import sql_literal
from app.services.payments.fulfillment import escrow_hold_idempotency_key
from app.services.tickets.purchase import (
    add_ticket_to_checkout,
    issue_tickets_for_paid_order,
)
from tests.rls.conftest import (
    PgConn,
    apply_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)
from tests.test_event_release import (
    _default_instance_end,
    _insert_event,
    _insert_instance,
    _insert_ticket_type,
    _txn_count,
    seed_ledger_accounts,
)
from tests.test_order_creation import _PgClient
from tests.test_ticket_purchase import (
    CUSTOMER_A,
    _insert_success_payment,
    _paid_checkout_fixture,
    _ServiceWrapper,
)


def _full_release_due(starts_at: datetime) -> datetime:
    settlement_end = instance_settlement_end(starts_at, _default_instance_end(starts_at))
    return settlement_end + timedelta(hours=FULL_RELEASE_DELAY_HOURS)


def _db_apply_prepaid_success(
    db: PgConn, *, payment_id: str, reference: str, amount_ngwee: int
) -> str:
    observation = json.dumps(
        {
            "reference": reference,
            "amount_ngwee": amount_ngwee,
            "currency": "ZMW",
            "provider_reference": None,
            "source": "q1_batch_a_ticket_escrow",
        }
    )
    result = db.run(
        "SELECT public.apply_prepaid_collection_success("
        f"'{payment_id}'::uuid, '00000000-0000-0000-0000-000000000001'::uuid, "
        f"'Q1 ticket prepaid success', {sql_literal(observation)}::jsonb);"
    )
    assert result.ok and result.rows, result.error
    return str(json.loads(result.rows[0])["result"])


def _escrow_hold_count(db: PgConn, order_id: str) -> int:
    row = db.run(
        f"""
        SELECT count(*)::text FROM public.ledger_transactions
        WHERE order_id = '{order_id}'::uuid AND kind = 'escrow_hold';
        """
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


@pytest.fixture
def service(db: PgConn) -> _ServiceWrapper:
    return _ServiceWrapper(client=_PgClient(db))


def test_ticket_spine_escrow_hold_then_release_only_after_settlement_end(
    db: PgConn, db_url_env: None, service: _ServiceWrapper
) -> None:
    """MoMo settlement RPC → escrow hold → issue → no vendor release until event end."""
    organiser = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    event_id = str(uuid.uuid4())
    instance_id = str(uuid.uuid4())
    ticket_type_id = str(uuid.uuid4())
    starts_at = datetime(2027, 3, 10, 18, 0, tzinfo=UTC)

    _insert_event(db, event_id=event_id, organiser_vendor_id=organiser)
    _insert_instance(db, instance_id=instance_id, event_id=event_id, starts_at=starts_at)
    _insert_ticket_type(db, type_id=ticket_type_id, event_id=event_id, price_ngwee=50_000)
    # The shop approval creates these accounts; the fixture shop never went through it.
    accounts = db.run(f"SELECT public.ensure_vendor_ledger_accounts('{organiser}'::uuid);")
    assert accounts.ok, accounts.error

    checkout = add_ticket_to_checkout(
        service,
        customer_id=CUSTOMER_A,
        instance_id=instance_id,
        ticket_type_id=ticket_type_id,
        qty=1,
    )
    payment_id = str(uuid.uuid4())
    reference = f"pay-{payment_id[:8]}"
    db.run(
        f"""
        INSERT INTO public.payments (
          id, checkout_group_id, provider, rail, lenco_reference, amount_ngwee, status
        ) VALUES (
          '{payment_id}', '{checkout.checkout_group_id}', 'lenco', 'mtn',
          '{reference}', {checkout.subtotal_ngwee}, 'ussd_pushed'
        );
        """
    )
    assert (
        _db_apply_prepaid_success(
            db,
            payment_id=payment_id,
            reference=reference,
            amount_ngwee=checkout.subtotal_ngwee,
        )
        == "applied"
    )
    assert _escrow_hold_count(db, checkout.order_id) == 1
    assert _txn_count(db, escrow_hold_idempotency_key(checkout.order_id)) == 1

    issued = issue_tickets_for_paid_order(service, checkout.order_id)
    assert issued.issued_count == 1

    during_event = evaluate_event_release(service, checkout.order_id, now=starts_at)
    assert during_event.outcome == "not_eligible"
    assert during_event.reason == "timers_not_met"
    assert _txn_count(db, full_release_key(checkout.order_id)) == 0

    released = evaluate_event_release(service, checkout.order_id, now=_full_release_due(starts_at))
    assert released.outcome == "released"
    assert _txn_count(db, full_release_key(checkout.order_id)) == 1


def test_vendor_release_rejected_mid_event(
    db: PgConn, db_url_env: None, service: _ServiceWrapper
) -> None:
    """Failure path: settlement-end + 24h not reached → must not post vendor release."""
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
    db.run(
        f"""
        INSERT INTO public.payments (
          id, checkout_group_id, provider, rail, lenco_reference, amount_ngwee, status
        ) VALUES (
          '{payment_id}', '{checkout.checkout_group_id}', 'lenco', 'mtn',
          '{reference}', {checkout.subtotal_ngwee}, 'ussd_pushed'
        );
        """
    )
    assert (
        _db_apply_prepaid_success(
            db,
            payment_id=payment_id,
            reference=reference,
            amount_ngwee=checkout.subtotal_ngwee,
        )
        == "applied"
    )
    issue_tickets_for_paid_order(service, checkout.order_id)

    starts_row = db.run(
        f"""
        SELECT ei.starts_at::text
        FROM public.order_item_tickets oit
        JOIN public.event_instances ei ON ei.id = oit.instance_id
        JOIN public.order_items oi ON oi.id = oit.order_item_id
        WHERE oi.order_id = '{checkout.order_id}';
        """
    )
    assert starts_row.ok and starts_row.rows
    starts_at = datetime.fromisoformat(starts_row.rows[0].replace(" ", "T", 1)).replace(tzinfo=UTC)
    too_early = evaluate_event_release(
        service, checkout.order_id, now=starts_at + timedelta(hours=1)
    )
    assert too_early.outcome in {"not_eligible", "held"}
    assert _txn_count(db, full_release_key(checkout.order_id)) == 0


def test_ticket_order_without_settled_funds_never_releases(
    db: PgConn, db_url_env: None, service: _ServiceWrapper
) -> None:
    """A payment row marked ``success`` by hand funds nothing, so nothing may be released.

    The app writes ``success`` only inside ``apply_prepaid_collection_success``, which posts
    the escrow hold in the same transaction (first test). This is the belt to those braces.
    """
    fixture = _paid_checkout_fixture(db)
    checkout = add_ticket_to_checkout(
        service,
        customer_id=CUSTOMER_A,
        instance_id=fixture["instance_id"],
        ticket_type_id=fixture["ticket_type_id"],
        qty=1,
    )
    _insert_success_payment(
        db, checkout_group_id=checkout.checkout_group_id, amount_ngwee=checkout.subtotal_ngwee
    )
    issue_tickets_for_paid_order(service, checkout.order_id)
    assert _escrow_hold_count(db, checkout.order_id) == 0

    long_after = datetime.now(UTC) + timedelta(days=3650)
    result = evaluate_event_release(service, checkout.order_id, now=long_after)
    assert result.outcome == "not_eligible"
    assert result.reason == "escrow_not_held"
    assert _txn_count(db, full_release_key(checkout.order_id)) == 0
