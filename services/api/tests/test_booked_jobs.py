"""Where a booked job stands: unpaid, to do, waiting for the customer, finished."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from app.routers import admin_boards_service_requests as board
from app.routers.job_completion import confirm_job_completion, mark_job_complete
from app.services.orders.state import SYSTEM_ACTOR_ID, ActorRole, OrderEvent, transition_order
from app.services.rfq.booked_jobs import BookedJob, list_booked_jobs
from app.services.rfq.booking import booking_awaits_payment
from tests.rls.conftest import PgConn
from tests.test_rfq import FakeSupabaseClient
from tests.test_service_escrow import CUSTOMER_A
from tests.test_service_escrow import db as db
from tests.test_service_escrow import db_url_env as db_url_env
from tests.test_service_order_steps import _accept, _pay
from tests.test_service_order_steps import shop as shop

pytestmark = pytest.mark.usefixtures("db_url_env")


def _job(job_id: str, *, vendor_id: str | None = None, completed: bool = False) -> BookedJob | None:
    jobs = list_booked_jobs(vendor_id=vendor_id, include_completed=completed)
    return next((job for job in jobs if job.id == job_id), None)


def _stage(job_id: str) -> str | None:
    job = _job(job_id)
    return job.stage if job else None


def test_stage_follows_the_money_and_both_sides(db: PgConn, shop: tuple[str, str]) -> None:
    vendor_id, owner = shop
    booking = _accept(db, vendor_id)
    assert _stage(booking.job_id) == "unpaid"
    assert booking_awaits_payment(booking.order_id) is True
    _pay(db, booking)
    assert _stage(booking.job_id) == "to_do"
    assert booking_awaits_payment(booking.order_id) is False
    mark_job_complete(booking.job_id, owner)
    assert _stage(booking.job_id) == "to_confirm"
    confirm_job_completion(booking.job_id, actor_id=CUSTOMER_A)
    assert _stage(booking.job_id) is None
    finished = _job(booking.job_id, vendor_id=vendor_id, completed=True)
    assert finished is not None and finished.stage == "completed"
    assert (finished.order_id, finished.total_ngwee) == (booking.order_id, booking.total_job_ngwee)


def test_only_the_shops_own_jobs_and_no_cancelled_ones(db: PgConn, shop: tuple[str, str]) -> None:
    booking = _accept(db, shop[0])
    assert _job(booking.job_id, vendor_id=shop[0]) is not None
    assert _job(booking.job_id, vendor_id=str(uuid.uuid4())) is None
    transition_order(
        order_id=booking.order_id,
        event=OrderEvent.CANCEL,
        actor_role=ActorRole.SYSTEM,
        actor_id=SYSTEM_ACTOR_ID,
        note="Unpaid for 12 hours",
    )
    assert _job(booking.job_id, vendor_id=shop[0], completed=True) is None
    assert booking_awaits_payment(booking.order_id) is False


def test_staff_board_lists_the_longest_waiting_first(db: PgConn, shop: tuple[str, str]) -> None:
    first, second = _accept(db, shop[0]), _accept(db, shop[0])
    fake = FakeSupabaseClient()
    out = board.booked_jobs_board(service_client=SimpleNamespace(client=fake))
    ids = [str(row.id) for row in out.items]
    assert ids.index(first.job_id) < ids.index(second.job_id)
    row = next(row for row in out.items if str(row.id) == first.job_id)
    assert row.stage == "unpaid" and row.provider and row.category_label
