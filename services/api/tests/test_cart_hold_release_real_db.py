"""#1550 on a real Postgres: a cart edit frees only the buyer's own unordered hold.

Separate file on purpose: the critical real-stack job pins the node list of
``test_order_creation.py``. Fixtures are imported from it; skips without Postgres.
"""

from __future__ import annotations

import threading
import time
import uuid

import psycopg
from app.routers.cart import CartOwner, _free_own_checkout_holds
from app.routers.checkout import _supersede_own_pending_sessions as _supersede
from app.services.stock.claim import claim_reservation
from app.supabase_client import SupabaseServiceClient
from tests.rls.conftest import PgConn
from tests.test_checkout_session_reentry import (
    _clear_pending,
    _listing,
    _open_session,
    _other_customer,
    _place_cod,
    _stock,
)
from tests.test_order_creation import (
    CUSTOMER_ID,
    _group_status,
    _reservation_count,
    db,  # noqa: F401  (module-scoped fixture reuse)
    db_url_env,  # noqa: F401
    pg_service,  # noqa: F401
)

OWNER = CartOwner(cart_id="cart-1", user_id=CUSTOMER_ID, guest_token=None, is_guest=False)


def test_two_buyers_one_listing_only_the_editors_hold_is_released(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
) -> None:
    _clear_pending(db)
    listing_id = _listing(db, stock_qty=2)
    mine = _open_session(db, listing_id)
    theirs = _open_session(db, listing_id, customer_id=_other_customer(db))
    assert _stock(db, listing_id) == 0

    _free_own_checkout_holds(OWNER)

    assert _reservation_count(db, mine) == 0
    assert _group_status(db, mine) == "abandoned"
    assert _reservation_count(db, theirs) == 1
    assert _group_status(db, theirs) == "pending"
    assert _stock(db, listing_id) == 1


def test_an_ordered_session_keeps_its_stock(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    _clear_pending(db)
    listing_id = _listing(db, stock_qty=2)
    ordered = _open_session(db, listing_id)
    _place_cod(pg_service, ordered, listing_id, key=f"placed-{uuid.uuid4()}")

    _free_own_checkout_holds(OWNER)

    assert _group_status(db, ordered) == "completed"
    assert _stock(db, listing_id) == 1


def test_a_session_with_a_payment_keeps_its_hold(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
) -> None:
    _clear_pending(db)
    listing_id = _listing(db, stock_qty=2)
    paying = _open_session(db, listing_id)
    payment_id = str(uuid.uuid4())
    inserted = db.run(
        f"""
INSERT INTO public.payments (
  id, checkout_group_id, provider, rail, lenco_reference, amount_ngwee, status
) VALUES (
  '{payment_id}', '{paying}', 'lenco', 'mtn', 'ord-{payment_id}', 30000, 'ussd_pushed'
);
"""
    )
    assert inserted.ok, inserted.error

    _free_own_checkout_holds(OWNER)

    assert _group_status(db, paying) == "pending"
    assert _reservation_count(db, paying) == 1
    assert _stock(db, listing_id) == 1


def test_remove_then_readd_the_last_unit_is_never_out_of_stock(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
) -> None:
    _clear_pending(db)
    listing_id = _listing(db, stock_qty=1)
    _open_session(db, listing_id)
    assert _stock(db, listing_id) == 0  # the buyer's own hold made it look sold out

    _free_own_checkout_holds(OWNER)

    assert _stock(db, listing_id) == 1
    again = str(uuid.uuid4())
    db.run(
        f"""
INSERT INTO public.checkout_groups (
  id, customer_id, idempotency_key, subtotal_ngwee, delivery_fee_ngwee, total_ngwee, status
) VALUES ('{again}', '{CUSTOMER_ID}', 'chk-{again}', 30000, 0, 30000, 'pending');
"""
    )
    assert claim_reservation(
        listing_id=listing_id, checkout_group_id=again, qty=1, ttl_minutes=15
    ).claimed


def test_prepaid_orders_with_a_pending_group_keep_their_hold(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    """A prepaid order leaves the group 'pending': orders exist, hold must stay."""
    _clear_pending(db)
    listing_id = _listing(db, stock_qty=2)
    session_id = _open_session(db, listing_id)
    _place_cod(pg_service, session_id, listing_id, key=f"placed-{uuid.uuid4()}")
    flipped = db.run(
        f"UPDATE public.checkout_groups SET status = 'pending' WHERE id = '{session_id}';"
    )
    assert flipped.ok, flipped.error
    db.run(
        f"""
INSERT INTO public.stock_reservations (
  listing_id, checkout_group_id, qty, expires_at
) VALUES ('{listing_id}', '{session_id}', 1, now() + interval '15 minutes')
ON CONFLICT DO NOTHING;
"""
    )

    _free_own_checkout_holds(OWNER)

    assert _group_status(db, session_id) == "pending"
    assert _reservation_count(db, session_id) == 1


def test_a_payment_that_lands_while_the_cart_edit_waits_wins_the_race(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
) -> None:
    """Two connections: order creation holds the group row lock and adds a payment.

    The supersede waits on that lock. After the commit it must re-check the payment
    on a fresh snapshot instead of abandoning a group that just became payable.
    """
    _clear_pending(db)
    listing_id = _listing(db, stock_qty=2)
    session_id = _open_session(db, listing_id)

    with psycopg.connect(db.dsn) as writer:
        writer.execute(
            "SELECT 1 FROM public.checkout_groups WHERE id = %s AND customer_id = %s FOR UPDATE",
            (session_id, CUSTOMER_ID),
        )
        outcome: list[int] = []
        worker = threading.Thread(target=lambda: outcome.append(_supersede(CUSTOMER_ID)))
        worker.start()
        time.sleep(1.5)
        assert worker.is_alive(), "supersede should be blocked on the group row lock"
        payment_id = str(uuid.uuid4())
        writer.execute(
            "INSERT INTO public.payments (id, checkout_group_id, provider, rail, "
            "lenco_reference, amount_ngwee, status) "
            "VALUES (%s, %s, 'lenco', 'mtn', %s, 30000, 'ussd_pushed')",
            (payment_id, session_id, f"ord-{payment_id}"),
        )
        writer.commit()
        worker.join(timeout=30)

    assert not worker.is_alive()
    assert outcome == [0]
    assert _group_status(db, session_id) == "pending"
    assert _reservation_count(db, session_id) == 1
