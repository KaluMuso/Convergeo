"""A booked service from accept to done: which steps its order may take, and when.

Real database: the guarded order transition and the accept transaction are the point.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from app.errors import AppError
from app.routers.internal_order_jobs import _list_unaccepted_paid_candidates
from app.routers.job_completion import confirm_job_completion, mark_job_complete
from app.routers.vendor_orders import _available_vendor_actions
from app.services.logistics.alerts import list_unconfirmed_vendor_orders
from app.services.orders.events import emit_order_lifecycle
from app.services.orders.state import (
    SYSTEM_ACTOR_ID,
    ActorRole,
    OrderEvent,
    ServiceOrderStepError,
    transition_order,
)
from app.services.rfq.booking import create_booking
from app.services.rfq.engagement import AcceptResult, accept_quote, require_online_payment
from app.services.rfq.free_booking import request_free_booking
from tests.rls.conftest import PgConn
from tests.test_rfq import FakeSupabaseClient
from tests.test_service_escrow import CUSTOMER_A, _seed_job, _seed_quote
from tests.test_service_escrow import db as db
from tests.test_service_escrow import db_url_env as db_url_env

pytestmark = pytest.mark.usefixtures("db_url_env")
TOTAL = 250_000


class _NoClient:
    client: Any = None


@pytest.fixture
def shop(db: PgConn) -> tuple[str, str]:
    """(vendor id, owner id) of an active shop."""
    rows = db.run(
        "SELECT id::text || '|' || owner_user_id::text FROM public.vendors "
        f"WHERE status = 'active' AND owner_user_id <> '{CUSTOMER_A}' LIMIT 1"
    ).rows
    vendor_id, owner = rows[0].split("|")
    return vendor_id, owner


def _accept(db: PgConn, vendor_id: str) -> AcceptResult:
    job_id, quote_id = str(uuid.uuid4()), str(uuid.uuid4())
    _seed_job(db, job_id=job_id, customer_id=CUSTOMER_A)
    _seed_quote(db, quote_id=quote_id, job_id=job_id, vendor_id=vendor_id, amount_ngwee=TOTAL)
    return accept_quote(_NoClient(), job_id=job_id, quote_id=quote_id, customer_id=CUSTOMER_A)


def _pay(db: PgConn, booking: AcceptResult) -> None:
    payment = str(uuid.uuid4())
    result = db.run_script(
        f"""
        INSERT INTO public.payments(id,checkout_group_id,provider,rail,lenco_reference,
          amount_ngwee,status)
        VALUES ('{payment}','{booking.checkout_group_id}','lenco','mtn','ord-{payment}',
          {booking.deposit_ngwee},'ussd_pushed');
        SELECT public.apply_prepaid_collection_success('{payment}','{CUSTOMER_A}','test receipt',
          jsonb_build_object('reference','ord-{payment}','currency','ZMW','amount_ngwee',
            {booking.deposit_ngwee},'provider_reference','p-{payment}','source','test'));
        """
    )
    assert result.ok, result.error


def _one(db: PgConn, sql: str) -> str:
    result = db.run(sql)
    assert result.ok, result.error
    return result.rows[0] if result.rows else ""


def _statuses(db: PgConn, booking: AcceptResult) -> tuple[str, str]:
    return (
        _one(db, f"SELECT status FROM public.orders WHERE id = '{booking.order_id}'"),
        _one(db, f"SELECT status FROM public.jobs WHERE id = '{booking.job_id}'"),
    )


def test_paid_booking_can_be_done_and_confirmed(db: PgConn, shop: tuple[str, str]) -> None:
    vendor_id, owner = shop
    booking = _accept(db, vendor_id)
    with pytest.raises(AppError) as unpaid:
        mark_job_complete(booking.job_id, owner)
    assert (unpaid.value.code, unpaid.value.http_status) == ("service.not_paid", 409)

    _pay(db, booking)
    assert mark_job_complete(booking.job_id, owner).marked is True
    assert mark_job_complete(booking.job_id, owner).marked is False
    assert confirm_job_completion(booking.job_id, actor_id=CUSTOMER_A).released is True
    assert _statuses(db, booking) == ("completed", "completed")


@pytest.mark.parametrize(
    ("event", "role"),
    [
        (OrderEvent.CONFIRM, ActorRole.VENDOR),
        (OrderEvent.REJECT, ActorRole.SYSTEM),
    ],
)
def test_parcel_steps_are_refused_on_a_paid_booking(
    db: PgConn, shop: tuple[str, str], event: OrderEvent, role: ActorRole
) -> None:
    vendor_id, owner = shop
    booking = _accept(db, vendor_id)
    _pay(db, booking)
    with pytest.raises(ServiceOrderStepError):
        transition_order(
            order_id=booking.order_id,
            event=event,
            actor_role=role,
            actor_id=SYSTEM_ACTOR_ID if role == ActorRole.SYSTEM else owner,
            note="step",
            refund_path=True,
        )
    assert _statuses(db, booking) == ("placed", "accepted")
    assert mark_job_complete(booking.job_id, owner).marked is True


def test_provider_can_turn_down_a_paid_booking(db: PgConn, shop: tuple[str, str]) -> None:
    vendor_id, owner = shop
    booking = _accept(db, vendor_id)
    _pay(db, booking)
    assert _available_vendor_actions(status="placed", fulfilment="pickup", service=True) == [
        "reject"
    ]
    transition_order(
        order_id=booking.order_id,
        event=OrderEvent.REJECT,
        actor_role=ActorRole.VENDOR,
        actor_id=owner,
        note="Can't come that day",
        refund_path=True,
    )
    assert _statuses(db, booking) == ("cancelled", "cancelled")


def test_paid_booking_is_not_chased_as_an_unaccepted_order(
    db: PgConn, shop: tuple[str, str]
) -> None:
    booking = _accept(db, shop[0])
    _pay(db, booking)
    db.run(
        "UPDATE public.orders SET created_at = now() - interval '3 days' "
        f"WHERE id = '{booking.order_id}'"
    )
    now = datetime.now(UTC) + timedelta(days=2)
    due = _list_unaccepted_paid_candidates(
        limit=200, cursor=None, now=now, hours=24, since=now - timedelta(days=30)
    )
    assert booking.order_id not in due
    assert booking.order_id not in {row["order_id"] for row in list_unconfirmed_vendor_orders()}


def test_cancelling_an_unpaid_booking_closes_its_job(db: PgConn, shop: tuple[str, str]) -> None:
    booking = _accept(db, shop[0])
    other = _accept(db, shop[0])
    transition_order(
        order_id=booking.order_id,
        event=OrderEvent.CANCEL,
        actor_role=ActorRole.SYSTEM,
        actor_id=SYSTEM_ACTOR_ID,
        note="Unpaid for 12 hours",
    )
    assert _statuses(db, booking) == ("cancelled", "cancelled")
    assert _statuses(db, other) == ("placed", "accepted")
    audit = _one(
        db,
        "SELECT after ->> 'reason' FROM public.audit_log WHERE action = 'job.cancelled' "
        f"AND entity_id = '{booking.job_id}'",
    )
    assert audit == "Unpaid for 12 hours"


def test_provider_hears_about_the_job_when_it_is_paid_not_before(
    db: PgConn, shop: tuple[str, str]
) -> None:
    booking = _accept(db, shop[0])
    sent = _one(
        db,
        "SELECT count(*)::text FROM public.notification_outbox "
        f"WHERE payload ->> 'job_id' = '{booking.job_id}'",
    )
    assert sent == "0"


def test_paid_notice_is_about_the_job_for_services_and_the_order_for_goods() -> None:
    fake = FakeSupabaseClient()
    fake.table("vendors").rows.append({"id": "v1", "owner_user_id": "owner"})
    fake.table("order_items").rows.extend(
        [
            {"id": "i1", "order_id": "svc", "item_kind": "service_deposit"}
            | {"unit_price_ngwee": 100},
            {"id": "i2", "order_id": "goods", "item_kind": "product", "unit_price_ngwee": 100},
        ]
    )
    fake.table("order_item_services").rows.append(
        {"order_item_id": "i1", "job_id": "j1", "quote_id": "q1"}
    )
    fake.table("job_quotes").rows.append({"id": "q1", "amount_ngwee": 200})
    for order_id in ("svc", "goods"):
        emit_order_lifecycle(
            fake, event="order_placed", order_row={"id": order_id, "vendor_id": "v1"}
        )
    service, goods = fake.table("notification_outbox").rows
    assert (service["template"], goods["template"]) == (
        "service_quote_accepted",
        "vendor_new_order",
    )
    assert service["payload"]["deposit_ngwee"] == 100
    assert service["payload"]["total_job_ngwee"] == 200


def test_shop_still_hears_about_a_paid_order_when_the_lookup_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*_: Any) -> None:
        raise RuntimeError("timeout")

    monkeypatch.setattr("app.services.orders.events.paid_service_notice", broken)
    fake = FakeSupabaseClient()
    fake.table("vendors").rows.append({"id": "v1", "owner_user_id": "owner"})
    emit_order_lifecycle(fake, event="order_placed", order_row={"id": "o1", "vendor_id": "v1"})
    assert [row["template"] for row in fake.table("notification_outbox").rows] == [
        "vendor_new_order"
    ]


def test_suspended_provider_cannot_be_booked_any_way(db: PgConn, shop: tuple[str, str]) -> None:
    vendor_id, _ = shop
    service_id = str(uuid.uuid4())
    seeded = db.run(
        "INSERT INTO public.services (id, vendor_id, category, title, status, is_free) "
        f"VALUES ('{service_id}', '{vendor_id}', 'cleaning', 'Free quote', "
        "'active', true)"
    )
    assert seeded.ok, seeded.error
    db.run(f"UPDATE public.vendors SET status = 'suspended' WHERE id = '{vendor_id}'")
    try:
        with pytest.raises(AppError) as accepted:
            _accept(db, vendor_id)
        with pytest.raises(AppError) as free:
            request_free_booking(
                service_id=service_id, customer_id=CUSTOMER_A, idempotency_key="k-12345678"
            )
    finally:
        db.run(f"UPDATE public.vendors SET status = 'active' WHERE id = '{vendor_id}'")
    fake = FakeSupabaseClient()
    fake.table("services").rows.append(
        {"id": service_id, "vendor_id": vendor_id, "status": "active", "bookable": True}
        | {"booking_price_ngwee": 100, "category": "cleaning", "title": "Clean"}
    )
    fake.table("vendors").rows.append(
        {"id": vendor_id, "owner_user_id": "someone", "status": "suspended"}
    )
    with pytest.raises(AppError) as booked:
        create_booking(
            fake, service_id=service_id, customer_id=CUSTOMER_A, idempotency_key="k-12345678"
        )
    key = "services.booking.errors.providerUnavailable"
    for error in (accepted, free, booked):
        assert error.value.http_status == 409
        assert (error.value.details or {})["message_key"] == key


def test_no_booking_starts_while_online_payment_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PAYMENTS_ENABLED", raising=False)
    with pytest.raises(AppError) as exc:
        require_online_payment()
    assert (exc.value.code, exc.value.http_status) == ("payments_disabled", 503)
