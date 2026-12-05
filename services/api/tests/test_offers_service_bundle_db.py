"""W8 bundles that contain a service, on real Postgres (money path).

The booking of a bundle's service is made at its allocated share of the bundle
price: the quote amount IS that price, so the deposit, the 12% commission snapshot
and every refund base read what was paid. The offer terms are frozen on the
deposit item, the offer row is locked and re-checked inside the accept transaction,
and one booking pairs with one set of the other members.

Same disposable-database contract as test_service_escrow.py.
"""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Generator
from typing import Any

import pytest
from app.errors import AppError
from app.services.commissions.engine import compute_order_commission
from app.services.offers.service_bookings import (
    ServiceBookingPrice,
    pending_service_lines_from_rows,
)
from app.services.orders.create import _consume_service_bookings_sql, _lock_live_offers_sql
from app.services.rfq.engagement import DEFAULT_SERVICE_COMMISSION_BPS, AcceptResult, accept_quote
from app.services.stock.claim import sql_uuid
from tests.rls.conftest import (
    PgConn,
    apply_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)

CUSTOMER = "11111111-1111-1111-1111-111111111111"
OTHER_CUSTOMER = "22222222-2222-2222-2222-222222222222"
LIST_NGWEE = 100_000
FINAL_NGWEE = 80_000


class _Svc:
    client: Any = None


_SERVICE = _Svc()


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
    previous = os.environ.get("SUPABASE_DB_URL")
    os.environ["SUPABASE_DB_URL"] = db.dsn
    yield
    if previous is None:
        os.environ.pop("SUPABASE_DB_URL", None)
    else:
        os.environ["SUPABASE_DB_URL"] = previous


def _vendor(conn: PgConn) -> str:
    result = conn.run("SELECT id::text FROM public.vendors LIMIT 1")
    assert result.ok and result.rows
    return result.rows[0]


def _offer(conn: PgConn, vendor_id: str, *, status: str = "active", paused: bool = False) -> str:
    offer_id = str(uuid.uuid4())
    result = conn.run(
        f"""
        INSERT INTO public.offers
          (id, vendor_id, offer_type, status, title, bundle_pricing, bundle_price_ngwee,
           paused_by_admin)
        VALUES ('{offer_id}', '{vendor_id}', 'bundle', '{status}', 'Shoot + frame',
                'fixed_price', 150000, {str(paused).lower()});
        """
    )
    assert result.ok, result.error
    return offer_id


def _booking(
    conn: PgConn, customer_id: str, vendor_id: str, *, total: int = FINAL_NGWEE
) -> tuple[str, str]:
    job_id, quote_id = str(uuid.uuid4()), str(uuid.uuid4())
    conn.run(
        f"""
        INSERT INTO public.jobs (id, customer_id, category, description, status)
        VALUES ('{job_id}', '{customer_id}', 'home_services', 'Bundle service', 'open');
        INSERT INTO public.job_quotes (id, job_id, provider_vendor_id, amount_ngwee, status)
        VALUES ('{quote_id}', '{job_id}', '{vendor_id}', {total}, 'submitted');
        """
    )
    return job_id, quote_id


def _price(offer_id: str, *, final: int = FINAL_NGWEE) -> ServiceBookingPrice:
    service_id = str(uuid.uuid4())
    return ServiceBookingPrice(
        offer_id=offer_id,
        service_id=service_id,
        list_total_ngwee=LIST_NGWEE,
        final_total_ngwee=final,
        snapshot={
            "offer_id": offer_id,
            "offer_type": "bundle",
            "kind": "service",
            "service_id": service_id,
            "line_list_total_ngwee": LIST_NGWEE,
            "line_final_total_ngwee": final,
            "line_qty": 1,
        },
    )


def _book(
    db: PgConn, offer_id: str, customer_id: str = CUSTOMER, *, final: int = FINAL_NGWEE
) -> tuple[AcceptResult, str, str]:
    vendor_id = _vendor(db)
    job_id, quote_id = _booking(db, customer_id, vendor_id, total=final)
    result = accept_quote(
        _SERVICE,
        job_id=job_id,
        quote_id=quote_id,
        customer_id=customer_id,
        offer=_price(offer_id, final=final),
    )
    return result, job_id, quote_id


class TestBundleServiceBooking:
    def test_booking_freezes_bundle_price_and_commission_is_on_paid_amount(
        self, db: PgConn, db_url_env: None
    ) -> None:
        offer_id = _offer(db, _vendor(db))
        result, _, _ = _book(db, offer_id)

        assert result.total_job_ngwee == FINAL_NGWEE
        assert result.deposit_ngwee == FINAL_NGWEE  # pilot: 100% upfront
        assert result.offer_discount_ngwee == LIST_NGWEE - FINAL_NGWEE
        row = db.run(
            f"""
            SELECT offer_id::text, unit_price_ngwee::text, list_unit_price_ngwee::text,
                   offer_discount_ngwee::text, offer_snapshot ->> 'kind'
            FROM public.order_items WHERE id = '{result.deposit_order_item_id}';
            """
        )
        assert row.ok and row.rows, row.error
        assert row.rows[0].split("|") == [
            offer_id,
            str(FINAL_NGWEE),
            str(LIST_NGWEE),
            str(LIST_NGWEE - FINAL_NGWEE),
            "service",
        ]
        snapshot_row = db.run(
            f"SELECT commission_snapshot::text FROM public.orders WHERE id = '{result.order_id}';"
        )
        snapshot = json.loads(snapshot_row.rows[0])
        commission = compute_order_commission(snapshot).commission_ngwee
        # 12% of what the customer pays, NOT of the list price.
        assert commission == FINAL_NGWEE * DEFAULT_SERVICE_COMMISSION_BPS // 10_000
        assert commission == result.commission_ngwee
        assert commission != LIST_NGWEE * DEFAULT_SERVICE_COMMISSION_BPS // 10_000
        # Refunds read order_items: the refundable base is the paid amount.
        gross = db.run(
            f"SELECT sum(qty * unit_price_ngwee)::text FROM public.order_items "
            f"WHERE order_id = '{result.order_id}';"
        )
        assert gross.rows == [str(FINAL_NGWEE)]

    def test_replay_reports_the_frozen_discount_and_creates_nothing_new(
        self, db: PgConn, db_url_env: None
    ) -> None:
        offer_id = _offer(db, _vendor(db))
        first, job_id, quote_id = _book(db, offer_id)
        again = accept_quote(
            _SERVICE,
            job_id=job_id,
            quote_id=quote_id,
            customer_id=CUSTOMER,
            offer=_price(offer_id),
        )
        assert again.replayed is True
        assert again.offer_discount_ngwee == first.offer_discount_ngwee
        assert again.order_id == first.order_id

    def test_quote_amount_must_equal_the_allocated_price(
        self, db: PgConn, db_url_env: None
    ) -> None:
        offer_id = _offer(db, _vendor(db))
        job_id, quote_id = _booking(db, CUSTOMER, _vendor(db), total=LIST_NGWEE)
        with pytest.raises(AppError) as exc:
            accept_quote(
                _SERVICE,
                job_id=job_id,
                quote_id=quote_id,
                customer_id=CUSTOMER,
                offer=_price(offer_id),
            )
        assert exc.value.code == "offers.invalid_allocation"
        # Nothing was created.
        assert db.run(f"SELECT status FROM public.job_quotes WHERE id = '{quote_id}';").rows == [
            "submitted"
        ]

    def test_paused_or_archived_offer_cannot_price_a_booking(
        self, db: PgConn, db_url_env: None
    ) -> None:
        for kwargs in ({"paused": True}, {"status": "archived"}):
            offer_id = _offer(db, _vendor(db), **kwargs)
            job_id, quote_id = _booking(db, CUSTOMER, _vendor(db))
            with pytest.raises(AppError) as exc:
                accept_quote(
                    _SERVICE,
                    job_id=job_id,
                    quote_id=quote_id,
                    customer_id=CUSTOMER,
                    offer=_price(offer_id),
                )
            assert exc.value.code == "offers.expired"
            assert exc.value.http_status == 409
            assert db.run(f"SELECT status FROM public.jobs WHERE id = '{job_id}';").rows == ["open"]

    def test_second_open_booking_for_the_same_offer_is_refused(
        self, db: PgConn, db_url_env: None
    ) -> None:
        offer_id = _offer(db, _vendor(db))
        _book(db, offer_id)
        job_id, quote_id = _booking(db, CUSTOMER, _vendor(db))
        with pytest.raises(AppError) as exc:
            accept_quote(
                _SERVICE,
                job_id=job_id,
                quote_id=quote_id,
                customer_id=CUSTOMER,
                offer=_price(offer_id),
            )
        assert exc.value.code == "offers.service_booking_pending"
        assert db.run(f"SELECT status FROM public.job_quotes WHERE id = '{quote_id}';").rows == [
            "submitted"
        ]
        # Another customer is not blocked by it.
        other, _, _ = _book(db, offer_id, OTHER_CUSTOMER)
        assert other.replayed is False

    def test_cancelled_booking_does_not_block_a_new_one(self, db: PgConn, db_url_env: None) -> None:
        offer_id = _offer(db, _vendor(db))
        first, _, _ = _book(db, offer_id)
        db.run(f"UPDATE public.orders SET status = 'cancelled' WHERE id = '{first.order_id}';")
        again, _, _ = _book(db, offer_id)
        assert again.replayed is False


def _pay(db: PgConn, booked: AcceptResult) -> None:
    payment_id = str(uuid.uuid4())
    result = db.run(
        f"""
        INSERT INTO public.payments
          (id, checkout_group_id, provider, rail, lenco_reference, amount_ngwee, status)
        VALUES ('{payment_id}', '{booked.checkout_group_id}', 'lenco', 'mtn',
                'pay-{payment_id[:8]}', {booked.deposit_ngwee}, 'success');
        UPDATE public.checkout_groups SET status = 'completed'
        WHERE id = '{booked.checkout_group_id}';
        """
    )
    assert result.ok, result.error


def _guard(db: PgConn, item_id: str, customer_id: str = CUSTOMER) -> str | None:
    script = (
        "BEGIN;\n"
        + "\n".join(_consume_service_bookings_sql([item_id], sql_uuid(customer_id, "customer_id")))
        + "\nROLLBACK;"
    )
    result = db.run(script)
    return None if result.ok else (result.error or "")


def _product_order(db: PgConn, customer_id: str, vendor_id: str) -> str:
    group_id, order_id = str(uuid.uuid4()), str(uuid.uuid4())
    result = db.run(
        f"""
        INSERT INTO public.checkout_groups
          (id, customer_id, idempotency_key, subtotal_ngwee, delivery_fee_ngwee,
           total_ngwee, status)
        VALUES ('{group_id}', '{customer_id}', 'bundle-prod-{group_id}', 5000, 0, 5000,
                'pending');
        INSERT INTO public.orders
          (id, checkout_group_id, vendor_id, customer_id, status, fulfilment,
           delivery_fee_ngwee, cod, commission_snapshot)
        VALUES ('{order_id}', '{group_id}', '{vendor_id}', '{customer_id}', 'placed',
                'pickup', 0, false, '{{}}'::jsonb);
        """
    )
    assert result.ok, result.error
    return order_id


def _consume(db: PgConn, offer_id: str, booking_item_id: str) -> str:
    """Place a product order whose line priced a set from the booking; returns its order id."""
    order_id = _product_order(db, CUSTOMER, _vendor(db))
    snapshot = json.dumps({"offer_id": offer_id, "service_order_item_id": booking_item_id})
    result = db.run(
        f"""
        INSERT INTO public.order_items
          (id, order_id, item_kind, qty, unit_price_ngwee, offer_id, offer_snapshot)
        VALUES ('{uuid.uuid4()}', '{order_id}', 'product', 1, 5000, '{offer_id}',
                '{snapshot}'::jsonb);
        """
    )
    assert result.ok, result.error
    return order_id


class TestConsumeGuard:
    def test_open_unused_paid_booking_passes(self, db: PgConn, db_url_env: None) -> None:
        offer_id = _offer(db, _vendor(db))
        booked, _, _ = _book(db, offer_id)
        _pay(db, booked)
        assert _guard(db, booked.deposit_order_item_id) is None

    def test_unpaid_booking_cannot_discount_a_set(self, db: PgConn, db_url_env: None) -> None:
        offer_id = _offer(db, _vendor(db))
        booked, _, _ = _book(db, offer_id)
        error = _guard(db, booked.deposit_order_item_id)
        assert error is not None and "FIXA_OFFER_SERVICE_UNPAID" in error

    def test_cancelled_booking_is_unavailable(self, db: PgConn, db_url_env: None) -> None:
        offer_id = _offer(db, _vendor(db))
        booked, _, _ = _book(db, offer_id)
        db.run(f"UPDATE public.orders SET status = 'cancelled' WHERE id = '{booked.order_id}';")
        error = _guard(db, booked.deposit_order_item_id)
        assert error is not None and "FIXA_OFFER_SERVICE_UNAVAILABLE" in error

    def test_expired_checkout_is_unavailable(self, db: PgConn, db_url_env: None) -> None:
        offer_id = _offer(db, _vendor(db))
        booked, _, _ = _book(db, offer_id)
        db.run(
            f"UPDATE public.checkout_groups SET status = 'expired' "
            f"WHERE id = '{booked.checkout_group_id}';"
        )
        error = _guard(db, booked.deposit_order_item_id)
        assert error is not None and "FIXA_OFFER_SERVICE_UNAVAILABLE" in error

    def test_someone_elses_booking_is_unavailable(self, db: PgConn, db_url_env: None) -> None:
        offer_id = _offer(db, _vendor(db))
        booked, _, _ = _book(db, offer_id)
        error = _guard(db, booked.deposit_order_item_id, OTHER_CUSTOMER)
        assert error is not None and "FIXA_OFFER_SERVICE_UNAVAILABLE" in error

    def test_a_booking_prices_only_one_set(self, db: PgConn, db_url_env: None) -> None:
        offer_id = _offer(db, _vendor(db))
        booked, _, _ = _book(db, offer_id)
        _pay(db, booked)
        _consume(db, offer_id, booked.deposit_order_item_id)
        error = _guard(db, booked.deposit_order_item_id)
        assert error is not None and "FIXA_OFFER_SERVICE_USED" in error
        # Once consumed, the customer may book the service for the offer again.
        again, _, _ = _book(db, offer_id)
        assert again.replayed is False

    def test_cancelling_the_product_order_frees_the_booking(
        self, db: PgConn, db_url_env: None
    ) -> None:
        offer_id = _offer(db, _vendor(db))
        booked, _, _ = _book(db, offer_id)
        _pay(db, booked)
        product_order = _consume(db, offer_id, booked.deposit_order_item_id)
        assert "SERVICE_USED" in (_guard(db, booked.deposit_order_item_id) or "")
        db.run(f"UPDATE public.orders SET status = 'cancelled' WHERE id = '{product_order}';")
        # The booking is still open and unused: the next checkout may consume it.
        assert _guard(db, booked.deposit_order_item_id) is None


ADMIN = "66666666-6666-6666-6666-666666666666"


def _place(
    db: PgConn,
    offer_id: str,
    item_id: str,
    customer_id: str = CUSTOMER,
    *,
    claim_booking: bool = True,
) -> str | None:
    """Run the placement lock + booking consume as create_orders does; None = accepted."""
    customer_sql = sql_uuid(customer_id, "customer_id")
    booked = {offer_id: {item_id}} if claim_booking else None
    statements = [
        *_lock_live_offers_sql([offer_id], customer_sql, booked),
        *_consume_service_bookings_sql([item_id], customer_sql),
    ]
    result = db.run("BEGIN;\n" + "\n".join(statements) + "\nROLLBACK;")
    return None if result.ok else (result.error or "")


def _set_offer(db: PgConn, offer_id: str, sets: str) -> None:
    result = db.run(f"UPDATE public.offers SET {sets} WHERE id = '{offer_id}';")
    assert result.ok, result.error


_ENDED = "starts_at = now() - interval '2 days', ends_at = now() - interval '1 day'"


class TestBookedCustomerKeepsTheBundlePrice:
    """King, 5 Dec: an offer may end/pause/archive with open bookings; booked customers keep it."""

    def _paid_booking(self, db: PgConn) -> tuple[str, str]:
        offer_id = _offer(db, _vendor(db))
        booked, _, _ = _book(db, offer_id)
        _pay(db, booked)
        return offer_id, booked.deposit_order_item_id

    def test_live_offer_still_places(self, db: PgConn, db_url_env: None) -> None:
        offer_id, item_id = self._paid_booking(db)
        assert _place(db, offer_id, item_id) is None

    def test_ended_archived_and_vendor_paused_bundle_still_places_for_the_booked_customer(
        self, db: PgConn, db_url_env: None
    ) -> None:
        for sets in (_ENDED, "status = 'archived'", "status = 'paused'"):
            offer_id, item_id = self._paid_booking(db)
            _set_offer(db, offer_id, sets)
            assert _place(db, offer_id, item_id) is None, sets

    def test_ended_bundle_is_refused_without_a_booking_claim(
        self, db: PgConn, db_url_env: None
    ) -> None:
        offer_id, item_id = self._paid_booking(db)
        _set_offer(db, offer_id, _ENDED)
        error = _place(db, offer_id, item_id, claim_booking=False)
        assert error is not None and "FIXA_OFFER_EXPIRED" in error

    def test_admin_paused_bundle_is_never_honoured(self, db: PgConn, db_url_env: None) -> None:
        offer_id, item_id = self._paid_booking(db)
        _set_offer(db, offer_id, "paused_by_admin = true")
        error = _place(db, offer_id, item_id)
        assert error is not None and "FIXA_OFFER_EXPIRED" in error

    def test_someone_elses_booking_does_not_open_an_ended_bundle(
        self, db: PgConn, db_url_env: None
    ) -> None:
        offer_id, item_id = self._paid_booking(db)
        _set_offer(db, offer_id, _ENDED)
        error = _place(db, offer_id, item_id, OTHER_CUSTOMER)
        assert error is not None and "FIXA_OFFER_EXPIRED" in error

    def test_a_booking_for_a_different_offer_does_not_open_this_one(
        self, db: PgConn, db_url_env: None
    ) -> None:
        _, item_id = self._paid_booking(db)
        other_offer = _offer(db, _vendor(db))
        _set_offer(db, other_offer, _ENDED)
        error = _place(db, other_offer, item_id)
        assert error is not None and "FIXA_OFFER_EXPIRED" in error

    def test_a_consumed_booking_does_not_place_a_second_set_on_an_ended_bundle(
        self, db: PgConn, db_url_env: None
    ) -> None:
        offer_id, item_id = self._paid_booking(db)
        _consume(db, offer_id, item_id)
        _set_offer(db, offer_id, _ENDED)
        error = _place(db, offer_id, item_id)
        assert error is not None and "FIXA_OFFER_SERVICE_USED" in error

    def test_cancelled_booking_does_not_open_an_ended_bundle(
        self, db: PgConn, db_url_env: None
    ) -> None:
        offer_id = _offer(db, _vendor(db))
        booked, _, _ = _book(db, offer_id)
        _pay(db, booked)
        db.run(f"UPDATE public.orders SET status = 'cancelled' WHERE id = '{booked.order_id}';")
        _set_offer(db, offer_id, _ENDED)
        error = _place(db, offer_id, booked.deposit_order_item_id)
        assert error is not None and "FIXA_OFFER_EXPIRED" in error


class TestServiceCancelAfterPlacement:
    def test_customer_cannot_cancel_a_consumed_service_order(
        self, db: PgConn, db_url_env: None
    ) -> None:
        from app.services.orders.state import ActorRole, OrderEvent, transition_order

        offer_id = _offer(db, _vendor(db))
        booked, _, _ = _book(db, offer_id)
        _pay(db, booked)
        product_order = _consume(db, offer_id, booked.deposit_order_item_id)
        with pytest.raises(AppError) as exc:
            transition_order(
                order_id=booked.order_id,
                event=OrderEvent.CANCEL,
                actor_role=ActorRole.CUSTOMER,
                actor_id=CUSTOMER,
                note="cancel after placement",
            )
        assert exc.value.code == "offers.service_booking_in_use"
        status = db.run(f"SELECT status FROM public.orders WHERE id = '{booked.order_id}';")
        assert status.rows == ["placed"]
        # With the set order cancelled the guard no longer fires (SQL level).
        db.run(f"UPDATE public.orders SET status = 'cancelled' WHERE id = '{product_order}';")
        assert _guard(db, booked.deposit_order_item_id) is None

    def test_admin_cancel_is_not_blocked_and_is_audit_logged(
        self, db: PgConn, db_url_env: None
    ) -> None:
        from app.services.orders.state import ActorRole, OrderEvent, transition_order

        offer_id = _offer(db, _vendor(db))
        booked, _, _ = _book(db, offer_id)
        _pay(db, booked)
        product_order = _consume(db, offer_id, booked.deposit_order_item_id)
        transition_order(
            order_id=booked.order_id,
            event=OrderEvent.CANCEL,
            actor_role=ActorRole.ADMIN,
            actor_id=ADMIN,
            note="dispute resolved: refund the service",
            refund_path=True,
        )
        status = db.run(f"SELECT status FROM public.orders WHERE id = '{booked.order_id}';")
        assert status.rows == ["cancelled"]
        logged = db.run(
            "SELECT count(*) FROM public.audit_log "
            f"WHERE action = 'offers.service_booking_override' AND entity_id = '{booked.order_id}';"
        )
        assert logged.rows == ["1"]
        # The set order keeps what it paid: it is untouched by the service cancel.
        kept = db.run(f"SELECT status FROM public.orders WHERE id = '{product_order}';")
        assert kept.rows == ["placed"]

    def test_set_delivered_then_service_disputed_and_refunded(
        self, db: PgConn, db_url_env: None
    ) -> None:
        """Set order delivered, service then disputed: the admin cancel is not blocked."""
        from app.services.orders.state import ActorRole, OrderEvent, transition_order

        offer_id = _offer(db, _vendor(db))
        booked, _, _ = _book(db, offer_id)
        _pay(db, booked)
        product_order = _consume(db, offer_id, booked.deposit_order_item_id)
        db.run(f"UPDATE public.orders SET status = 'delivered' WHERE id = '{product_order}';")
        # The customer's own cancel is still refused while the delivered set stands.
        with pytest.raises(AppError) as exc:
            transition_order(
                order_id=booked.order_id,
                event=OrderEvent.CANCEL,
                actor_role=ActorRole.CUSTOMER,
                actor_id=CUSTOMER,
                note="cancel",
            )
        assert exc.value.code == "offers.service_booking_in_use"
        # The dispute outcome (an admin cancel on the refund path) goes through.
        transition_order(
            order_id=booked.order_id,
            event=OrderEvent.CANCEL,
            actor_role=ActorRole.ADMIN,
            actor_id=ADMIN,
            note="dispute resolved: refund",
            refund_path=True,
        )
        status = db.run(f"SELECT status FROM public.orders WHERE id = '{booked.order_id}';")
        assert status.rows == ["cancelled"]
        kept = db.run(f"SELECT status FROM public.orders WHERE id = '{product_order}';")
        assert kept.rows == ["delivered"]


class TestPlacementLocksTheBookingOrder:
    def test_guard_takes_a_row_lock_on_the_booking_order(self) -> None:
        sql = "\n".join(
            _consume_service_bookings_sql([str(uuid.uuid4())], sql_uuid(CUSTOMER, "customer_id"))
        )
        assert "FOR UPDATE OF ord" in sql
        # The lock comes before the paid and used checks.
        assert sql.index("FOR UPDATE OF ord") < sql.index("OFFER_SERVICE_UNPAID") or (
            sql.index("FOR UPDATE OF ord") < sql.index("payments p")
        )


def test_old_paid_unconsumed_booking_still_blocks_a_repeat_service_only_discount(
    db: PgConn, db_url_env: None
) -> None:
    offer_id = _offer(db, _vendor(db))
    booked, _, _ = _book(db, offer_id)
    _pay(db, booked)
    db.run(
        f"UPDATE public.orders SET created_at = now() - interval '10 days' "
        f"WHERE id = '{booked.order_id}';"
    )
    job_id, quote_id = _booking(db, CUSTOMER, _vendor(db))
    with pytest.raises(AppError) as exc:
        accept_quote(
            _SERVICE, job_id=job_id, quote_id=quote_id, customer_id=CUSTOMER, offer=_price(offer_id)
        )
    assert exc.value.code == "offers.service_booking_pending"


def test_pending_rows_helper_matches_what_the_database_stores(db: PgConn, db_url_env: None) -> None:
    offer_id = _offer(db, _vendor(db))
    booked, _, _ = _book(db, offer_id)
    _pay(db, booked)
    stored = db.run(
        f"""
        SELECT json_build_object(
          'id', oi.id, 'offer_id', oi.offer_id, 'item_kind', oi.item_kind,
          'offer_snapshot', oi.offer_snapshot,
          'orders', json_build_object('id', o.id, 'customer_id', o.customer_id,
            'vendor_id', o.vendor_id, 'status', o.status, 'created_at', o.created_at,
            'checkout_groups', json_build_object('status', cg.status)))::text
        FROM public.order_items oi JOIN public.orders o ON o.id = oi.order_id
        JOIN public.checkout_groups cg ON cg.id = o.checkout_group_id
        WHERE oi.id = '{booked.deposit_order_item_id}';
        """
    )
    assert stored.ok and stored.rows
    pending = pending_service_lines_from_rows([json.loads(stored.rows[0])])
    assert len(pending) == 1
    assert pending[0].final_total_ngwee == FINAL_NGWEE
    assert pending[0].list_total_ngwee == LIST_NGWEE
    assert pending[0].offer_id == offer_id
