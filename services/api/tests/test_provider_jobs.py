"""What a provider sees of the jobs they won, and that they are not shown as parcels."""

from __future__ import annotations

import uuid

import pytest
from app.routers.job_completion import mark_job_complete
from app.routers.vendor_order_queue import _load_vendor_orders
from app.services.orders.service_orders import service_job_id
from tests.rls.conftest import PgConn
from tests.test_rfq import FakeSupabaseClient
from tests.test_rfq_matching import CUSTOMER, OWNER, VENDOR, _api, _job, _quote, _shop
from tests.test_rfq_matching import _env as _env
from tests.test_rfq_matching import fake as fake
from tests.test_service_escrow import db as db
from tests.test_service_escrow import db_url_env as db_url_env
from tests.test_service_order_steps import _accept, _pay
from tests.test_service_order_steps import shop as shop

JOB = "00000000-0000-4000-8000-00000000a001"
OTHER_VENDOR = "00000000-0000-4000-8000-00000000b001"
OTHER_OWNER = "00000000-0000-4000-8000-00000000b002"


@pytest.fixture
def no_bookings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.routers.provider_jobs.list_booked_jobs", lambda **_: [])


@pytest.mark.usefixtures("no_bookings")
def test_matched_shop_reads_a_job_but_it_is_not_booked(fake: FakeSupabaseClient) -> None:
    _job(fake, JOB)
    body = _api(fake, OWNER).get(f"/provider/jobs/{JOB}").json()
    assert body["job"]["description"] == "Fix the kitchen tap"
    assert body["job"]["service_area"] == "Lusaka"
    assert body["booked"] is None


@pytest.mark.usefixtures("no_bookings")
def test_unrelated_shop_and_customer_cannot_read_it(fake: FakeSupabaseClient) -> None:
    _job(fake, JOB)
    _shop(fake, OTHER_VENDOR, OTHER_OWNER, "beauty", "Lusaka")
    assert _api(fake, OTHER_OWNER).get(f"/provider/jobs/{JOB}").status_code == 403
    assert _api(fake, CUSTOMER).get(f"/provider/jobs/{JOB}").status_code in {403, 404}
    assert _api(fake, OWNER).get("/provider/jobs/not-a-job").status_code == 422


@pytest.mark.usefixtures("no_bookings")
def test_a_closed_job_is_only_for_shops_that_priced_it(fake: FakeSupabaseClient) -> None:
    _job(fake, JOB)
    fake.table("jobs").rows[-1]["status"] = "cancelled"
    assert _api(fake, OWNER).get(f"/provider/jobs/{JOB}").status_code == 404
    _quote(fake, JOB, vendor_id=VENDOR, status="declined")
    body = _api(fake, OWNER).get(f"/provider/jobs/{JOB}").json()
    assert body["job"]["status"] == "cancelled"


@pytest.mark.usefixtures("no_bookings")
def test_only_the_shops_own_price_is_shown(fake: FakeSupabaseClient) -> None:
    _job(fake, JOB)
    _shop(fake, OTHER_VENDOR, OTHER_OWNER, "plumbing", "Lusaka")
    _quote(fake, JOB, vendor_id=OTHER_VENDOR, status="submitted")
    assert _api(fake, OWNER).get(f"/provider/jobs/{JOB}").json()["job"]["own_quote"] is None
    _quote(fake, JOB, vendor_id=VENDOR, status="submitted")
    own = _api(fake, OWNER).get(f"/provider/jobs/{JOB}").json()["job"]["own_quote"]
    assert own["provider_vendor_id"] == VENDOR


@pytest.mark.usefixtures("db_url_env")
def test_won_job_is_listed_with_its_stage_and_only_to_the_winner(
    db: PgConn, shop: tuple[str, str]
) -> None:
    vendor_id, owner = shop
    booking = _accept(db, vendor_id)
    _pay(db, booking)
    client = FakeSupabaseClient()
    _shop(client, vendor_id, owner, "home-services", "Lusaka")
    _shop(client, str(uuid.uuid4()), OTHER_OWNER, "home-services", "Lusaka")

    def mine() -> dict[str, str]:
        items = _api(client, owner).get("/provider/booked-jobs").json()["items"]
        return {item["id"]: item["stage"] for item in items}

    assert mine()[booking.job_id] == "to_do"
    mark_job_complete(booking.job_id, owner)
    assert mine()[booking.job_id] == "to_confirm"
    assert _api(client, OTHER_OWNER).get("/provider/booked-jobs").json()["items"] == []


def test_order_list_leaves_out_booked_services(fake: FakeSupabaseClient) -> None:
    fake.table("orders").rows.extend(
        {"id": key, "vendor_id": VENDOR, "status": "placed", "created_at": "2026-12-01"}
        | {"commission_basis": basis}
        for key, basis in (("goods", None), ("service", "total_job_value"))
    )

    class _Client:
        client = fake

    assert [row["id"] for row in _load_vendor_orders(_Client(), VENDOR)] == ["goods"]


def test_service_order_points_at_its_job() -> None:
    client = FakeSupabaseClient()
    client.table("order_items").rows.extend(
        [
            {"id": "i1", "order_id": "o1", "item_kind": "service_deposit"},
            {"id": "i2", "order_id": "o2", "item_kind": "listing"},
        ]
    )
    client.table("order_item_services").rows.append({"order_item_id": "i1", "job_id": JOB})
    assert service_job_id(client, "o1") == JOB
    assert service_job_id(client, "o2") is None
