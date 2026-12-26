"""Phone numbers and the address on a job: only after payment, only for that job.

Real database, through the routes both apps call.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from app.routers.job_completion import confirm_job_completion, mark_job_complete
from app.services.orders.state import ActorRole, OrderEvent, transition_order
from app.services.rfq.booking import create_booking
from app.services.rfq.engagement import AcceptResult
from app.services.rfq.free_booking import request_free_booking
from tests.rls.conftest import PgConn
from tests.test_rfq import FakeSupabaseClient
from tests.test_rfq_matching import _api, _shop
from tests.test_rfq_matching import _env as _env
from tests.test_service_escrow import CUSTOMER_A
from tests.test_service_escrow import db as db
from tests.test_service_escrow import db_url_env as db_url_env
from tests.test_service_order_steps import _accept, _one, _pay
from tests.test_service_order_steps import shop as shop

pytestmark = pytest.mark.usefixtures("db_url_env")
STRANGER = "00000000-0000-4000-8000-00000000b002"
CUSTOMER_PHONE, SHOP_PHONE = "+260970000111", "+260970000222"
LANDMARK = "Blue gate behind the clinic"
PRIVATE = (CUSTOMER_PHONE, SHOP_PHONE, LANDMARK, "-15.4", "28.3")


@pytest.fixture
def details(db: PgConn, shop: tuple[str, str]) -> Iterator[tuple[str, str]]:
    """(the customer's saved address, somebody else's address), and both phone numbers."""
    mine, other = str(uuid.uuid4()), str(uuid.uuid4())
    before = _one(
        db, f"SELECT coalesce(contact_phone, '') FROM public.vendors WHERE id = '{shop[0]}'"
    )
    result = db.run_script(
        f"""
        UPDATE public.vendors SET contact_phone = '{SHOP_PHONE[1:]}' WHERE id = '{shop[0]}';
        INSERT INTO public.addresses (id, user_id, landmark, lat, lng, phone) VALUES
          ('{mine}', '{CUSTOMER_A}', '{LANDMARK}', -15.4, 28.3, '{CUSTOMER_PHONE}'),
          ('{other}', '{shop[1]}', 'Not yours', null, null, null);
        """
    )
    assert result.ok, result.error
    yield mine, other
    db.run_script(
        f"UPDATE public.vendors SET contact_phone = nullif('{before}', '') WHERE id = '{shop[0]}';"
    )


class _Job:
    """One accepted job, seen through both apps."""

    def __init__(self, booking: AcceptResult, shop: tuple[str, str]) -> None:
        self.id, self.shop = booking.job_id, shop
        self.client = FakeSupabaseClient()
        _shop(self.client, *shop, "home-services", "Lusaka")
        self.client.table("jobs").rows.append(
            {"id": self.id, "customer_id": CUSTOMER_A, "category": "home-services",
             "description": "Fix the tap", "status": "accepted", "created_at": "", "updated_at": ""}
        )  # fmt: skip
        self.client.table("job_quotes").rows.append(
            {"id": booking.quote_id, "job_id": self.id, "provider_vendor_id": shop[0],
             "amount_ngwee": 1, "status": "accepted", "message": None, "expires_at": None,
             "created_at": ""}
        )  # fmt: skip

    def customer(self) -> dict[str, Any]:
        response = _api(self.client, CUSTOMER_A).get(f"/jobs/{self.id}/booking")
        assert response.status_code == 200, response.text
        return dict(response.json())

    def provider(self) -> dict[str, Any]:
        response = _api(self.client, self.shop[1]).get(f"/provider/jobs/{self.id}")
        assert response.status_code == 200, response.text
        return dict(response.json())

    def set_address(self, address_id: str, user: str = CUSTOMER_A) -> int:
        answer = _api(self.client, user).put(
            f"/jobs/{self.id}/address", json={"address_id": address_id}
        )
        return int(answer.status_code)


def _hidden(job: _Job) -> bool:
    text = json.dumps([job.customer(), job.provider()])
    return not any(detail in text for detail in PRIVATE)


def test_details_appear_with_the_payment_and_go_when_the_job_ends(
    db: PgConn, shop: tuple[str, str], details: tuple[str, str]
) -> None:
    booking = _accept(db, shop[0])
    job = _Job(booking, shop)
    assert job.set_address(details[0]) == 200
    assert _hidden(job), "nothing before the payment"

    _pay(db, booking)
    seen = job.provider()["customer"]
    assert seen["phone"] == CUSTOMER_PHONE
    assert seen["address"]["landmark"] == LANDMARK
    assert seen["address"]["lat"] == -15.4
    assert job.customer()["provider_phone"] == SHOP_PHONE
    assert SHOP_PHONE not in json.dumps(job.provider())

    mark_job_complete(job.id, shop[1])
    assert job.provider()["customer"]["phone"] == CUSTOMER_PHONE
    confirm_job_completion(job.id, actor_id=CUSTOMER_A)
    assert job.customer()["stage"] == "completed"
    assert _hidden(job), "nothing after the job is confirmed"
    assert job.set_address(details[0]) == 409


def test_cancelled_booking_hides_the_details(
    db: PgConn, shop: tuple[str, str], details: tuple[str, str]
) -> None:
    booking = _accept(db, shop[0])
    job = _Job(booking, shop)
    _pay(db, booking)
    assert job.set_address(details[0]) == 200
    transition_order(
        order_id=booking.order_id,
        event=OrderEvent.REJECT,
        actor_role=ActorRole.VENDOR,
        actor_id=shop[1],
        note="cannot come",
        refund_path=True,
    )
    assert job.provider()["customer"] is None
    assert _api(job.client, CUSTOMER_A).get(f"/jobs/{job.id}/booking").status_code == 404
    assert job.set_address(details[0]) == 409


def test_only_the_two_sides_of_this_job_can_ask(
    db: PgConn, shop: tuple[str, str], details: tuple[str, str]
) -> None:
    paid, waiting = _accept(db, shop[0]), _accept(db, shop[0])
    job, other_job = _Job(paid, shop), _Job(waiting, shop)
    _pay(db, paid)
    _shop(job.client, str(uuid.uuid4()), STRANGER, "beauty", "Kitwe")
    for user in (STRANGER, shop[1]):
        assert _api(job.client, user).get(f"/jobs/{job.id}/booking").status_code == 403
        assert job.set_address(details[0], user) == 403
    assert _api(job.client, STRANGER).get(f"/provider/jobs/{job.id}").status_code == 403
    assert _hidden(other_job), "paying for one job does not open another"


def test_customer_can_only_use_their_own_address(
    db: PgConn, shop: tuple[str, str], details: tuple[str, str]
) -> None:
    booking = _accept(db, shop[0])
    job = _Job(booking, shop)
    _pay(db, booking)
    assert job.set_address(details[1]) == 404
    assert job.set_address(str(uuid.uuid4())) == 404
    assert job.provider()["customer"]["address"] is None
    assert job.set_address(details[0]) == 200
    logged = _one(
        db,
        "SELECT string_agg(after::text, ' ') FROM public.audit_log "
        f"WHERE entity_id = '{job.id}' AND action = 'job.address_set'",
    )
    assert details[0] in logged
    assert LANDMARK not in logged


def test_messages_about_the_job_carry_no_details(
    db: PgConn, shop: tuple[str, str], details: tuple[str, str]
) -> None:
    booking = _accept(db, shop[0])
    job = _Job(booking, shop)
    job.set_address(details[0])
    _pay(db, booking)
    mark_job_complete(job.id, shop[1])
    confirm_job_completion(job.id, actor_id=CUSTOMER_A)
    queued = _one(
        db,
        "SELECT coalesce(string_agg(payload::text, ' '), '') FROM public.notification_outbox "
        f"WHERE payload::text LIKE '%{job.id}%' OR payload::text LIKE '%{booking.order_id}%'",
    )
    assert job.id in queued
    assert not any(detail in queued for detail in PRIVATE)


def test_booking_notes_lose_contacts_before_the_provider_reads_them(
    db: PgConn, shop: tuple[str, str]
) -> None:
    note = "Gate code 5. Call 0977 123 456, plot 1234"
    paid, free = str(uuid.uuid4()), str(uuid.uuid4())
    result = db.run(
        "INSERT INTO public.services (id, vendor_id, category, title, status, is_free) "
        f"VALUES ('{free}', '{shop[0]}', 'cleaning', 'Free visit', 'active', true)"
    )
    assert result.ok, result.error
    client = FakeSupabaseClient()
    client.table("services").rows.append(
        {"id": paid, "vendor_id": shop[0], "status": "active", "bookable": True}
        | {"booking_price_ngwee": 10_000, "category": "cleaning", "title": "Clean"}
    )
    client.table("vendors").rows.append(
        {"id": shop[0], "owner_user_id": shop[1], "status": "active"}
    )
    booked = create_booking(
        client,
        service_id=paid,
        customer_id=CUSTOMER_A,
        idempotency_key=str(uuid.uuid4()),
        note=note,
    )
    request_free_booking(
        service_id=free, customer_id=CUSTOMER_A, idempotency_key=str(uuid.uuid4()), note=note
    )
    stored = _one(
        db,
        "SELECT string_agg(txt, ' | ') FROM ("
        f"SELECT description AS txt FROM public.jobs WHERE id = '{booked.job_id}' "
        f"UNION ALL SELECT note FROM public.service_free_bookings WHERE service_id = '{free}') s",
    )
    assert stored.count("Gate code 5") == 2
    assert "0977" not in stored
    assert "1234" not in stored
