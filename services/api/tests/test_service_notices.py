"""Each step of a posted, booked or free job tells the other side, once."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from app.errors import AppError
from app.routers.job_completion import confirm_job_completion, mark_job_complete
from app.routers.quotes import _tell_customer_about_price
from app.routers.vendor_orders import _load_vendor_for_owner
from app.services.notifications.adapters.email import render_email_html
from app.services.notifications.inventory import in_app_spec
from app.services.rfq.engagement import accept_quote
from app.services.rfq.free_booking import request_free_booking, transition_free_booking
from tests.rls.conftest import PgConn
from tests.test_rfq import FakeSupabaseClient
from tests.test_service_escrow import CUSTOMER_A, _seed_job, _seed_quote
from tests.test_service_escrow import db as db
from tests.test_service_escrow import db_url_env as db_url_env
from tests.test_service_order_steps import _accept, _NoClient, _one, _pay
from tests.test_service_order_steps import shop as shop

pytestmark = pytest.mark.usefixtures("db_url_env")
JOB_ID = "0f8fad5b-d9cb-469f-a165-70867728950e"


def _sent(db: PgConn, field: str, value: str) -> list[tuple[str, str]]:
    """(template, recipient) of every queued message about one job or booking."""
    result = db.run(
        "SELECT template || '|' || (payload ->> 'recipient_id') FROM public.notification_outbox "
        f"WHERE payload ->> '{field}' = '{value}' ORDER BY created_at, template"
    )
    assert result.ok, result.error
    return [(row.split("|")[0], row.split("|")[1]) for row in result.rows]


def test_done_and_confirmed_are_told_once(db: PgConn, shop: tuple[str, str]) -> None:
    vendor_id, owner = shop
    booking = _accept(db, vendor_id)
    _pay(db, booking)
    for _ in range(2):
        mark_job_complete(booking.job_id, owner)
    assert _sent(db, "job_id", booking.job_id) == [("service_job_done", CUSTOMER_A)]
    for _ in range(2):
        confirm_job_completion(booking.job_id, actor_id=CUSTOMER_A)
    assert _sent(db, "job_id", booking.job_id) == [
        ("service_job_done", CUSTOMER_A),
        ("service_job_confirmed", owner),
    ]


def test_providers_who_were_not_chosen_are_told(db: PgConn, shop: tuple[str, str]) -> None:
    other = str(uuid.uuid4())
    made = db.run(
        "INSERT INTO public.vendors (id, owner_user_id, display_name, slug, status) "
        f"SELECT '{other}', '22222222-2222-2222-2222-222222222222', 'Other', '{other}', 'active'"
    )
    assert made.ok, made.error
    job_id, chosen, live = (str(uuid.uuid4()) for _ in range(3))
    _seed_job(db, job_id=job_id, customer_id=CUSTOMER_A)
    _seed_quote(db, quote_id=chosen, job_id=job_id, vendor_id=shop[0], amount_ngwee=100_000)
    _seed_quote(db, quote_id=live, job_id=job_id, vendor_id=other, amount_ngwee=90_000)
    accept_quote(_NoClient(), job_id=job_id, quote_id=chosen, customer_id=CUSTOMER_A)
    assert _one(db, f"SELECT status FROM public.job_quotes WHERE id = '{live}'") == "declined"
    assert _one(db, f"SELECT status FROM public.job_quotes WHERE id = '{chosen}'") == "accepted"
    assert _sent(db, "job_id", job_id) == [
        ("service_price_not_chosen", "22222222-2222-2222-2222-222222222222")
    ]


@pytest.fixture
def free_service(db: PgConn, shop: tuple[str, str]) -> str:
    service_id = str(uuid.uuid4())
    made = db.run(
        "INSERT INTO public.services (id, vendor_id, category, title, status, is_free) "
        f"VALUES ('{service_id}', '{shop[0]}', 'cleaning', 'Free check', 'active', true)"
    )
    assert made.ok, made.error
    return service_id


def _ask(service_id: str, key: str) -> Any:
    return request_free_booking(
        service_id=service_id,
        customer_id=CUSTOMER_A,
        idempotency_key=key,
        preferred_date=date(2027, 1, 4),
    )


def test_free_booking_steps_reach_the_other_side(
    db: PgConn, shop: tuple[str, str], free_service: str
) -> None:
    owner = shop[1]
    booking = _ask(free_service, "key-00001")
    _ask(free_service, "key-00001")
    with pytest.raises(AppError):
        _ask(free_service, "key-00002")  # one open request at a time
    assert _sent(db, "booking_id", booking.id) == [("free_booking_requested", owner)]
    assert (
        _one(
            db,
            "SELECT count(*)::text FROM public.notification_outbox "
            f"WHERE template = 'free_booking_requested' AND payload ->> 'vendor_id' = '{shop[0]}' "
            "AND NOT EXISTS (SELECT 1 FROM public.service_free_bookings b "
            "WHERE b.id::text = payload ->> 'booking_id')",
        )
        == "0"
    )

    with pytest.raises(AppError):
        transition_free_booking(booking_id=booking.id, to="accepted", actor_id=CUSTOMER_A)
    transition_free_booking(booking_id=booking.id, to="accepted", actor_id=owner)
    transition_free_booking(booking_id=booking.id, to="cancelled", actor_id=CUSTOMER_A)
    assert _sent(db, "booking_id", booking.id) == [
        ("free_booking_requested", owner),
        ("free_booking_accepted", CUSTOMER_A),
        ("free_booking_cancelled", owner),
    ]


def test_declined_free_booking_tells_the_customer(
    db: PgConn, shop: tuple[str, str], free_service: str
) -> None:
    booking = _ask(free_service, "key-00003")
    transition_free_booking(booking_id=booking.id, to="declined", actor_id=shop[1])
    assert _sent(db, "booking_id", booking.id)[-1] == ("free_booking_declined", CUSTOMER_A)


def test_the_price_message_gets_the_shop_name() -> None:
    columns: list[str] = []

    class _Shops:
        def table(self, _name: str) -> _Shops:
            return self

        def select(self, wanted: str) -> _Shops:
            columns.extend(wanted.replace(" ", "").split(","))
            return self

        def eq(self, *_: Any) -> _Shops:
            return self

        def execute(self) -> Any:
            return type("R", (), {"data": [{"id": "v1", "display_name": "Mary"}]})()

    client = type("C", (), {"client": _Shops()})()
    assert _load_vendor_for_owner(client, "owner")["display_name"] == "Mary"
    assert "display_name" in columns


def test_customer_hears_about_every_new_price() -> None:
    fake = FakeSupabaseClient()
    now = datetime.now(UTC)
    for days in (7, 7, 8):  # the same price twice, then a new one on the same row
        _tell_customer_about_price(
            fake,
            job={"id": JOB_ID, "customer_id": "buyer"},
            vendor={"display_name": "Chanda Repairs"},
            quote_id="q1",
            expires_at=now + timedelta(days=days),
        )
    rows = fake.table("notification_outbox").rows
    assert {row["dedupe_key"] for row in rows} == {
        f"service_price_received:q1-{int((now + timedelta(days=days)).timestamp())}:whatsapp"
        for days in (7, 8)
    }
    assert rows[0]["payload"] == {
        "job_id": JOB_ID,
        "provider_name": "Chanda Repairs",
        "recipient_id": "buyer",
    }


@pytest.mark.parametrize(
    ("template", "payload", "link"),
    [
        ("service_price_received", {"job_id": JOB_ID}, f"/account/jobs/{JOB_ID}"),
        ("service_job_confirmed", {"job_id": JOB_ID}, f"/jobs/{JOB_ID}"),
        ("service_job_done", {"job_id": "../admin"}, "/account/jobs"),
        ("service_job_done", {}, "/account/jobs"),
        ("free_booking_requested", {"booking_id": JOB_ID}, "/jobs"),
    ],
)
def test_bell_opens_the_job(template: str, payload: dict[str, Any], link: str) -> None:
    spec = in_app_spec(template, payload, "someone")
    assert spec is not None and spec["link_path"] == link
    assert json.dumps(spec["params"]) == "{}"


def test_email_subject_shows_the_shop_name_as_written() -> None:
    subject, body, *_ = render_email_html(
        "service_price_received", payload={"provider_name": "Mary's & Co <b>", "job_id": "x"}
    )
    assert "Mary's & Co <b>" in subject
    assert "<b>" not in body.split("Mary", 1)[1][:40]
