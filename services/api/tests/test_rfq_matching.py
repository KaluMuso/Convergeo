"""Which providers a posted job reaches, and what quotes on it may do."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.main import create_app
from app.routers.internal_job_jobs import _jobs_with_live_quotes
from app.services.rfq import broadcast, quote_expiry
from app.services.rfq.matching import (
    CategoryTree,
    area_score,
    canonical_category,
    category_query_values,
)
from fastapi.testclient import TestClient
from tests.test_rfq import FakeSupabaseClient, _seed_service, _seed_vendor

CUSTOMER = "11111111-1111-1111-1111-111111111111"
OWNER = "33333333-3333-3333-3333-333333333333"
VENDOR = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
RIVAL_OWNER = "44444444-4444-4444-4444-444444444444"
RIVAL = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
INTERNAL = {"X-Internal-Token": "test-internal-job-jobs"}


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INTERNAL_JOB_JOBS_TOKEN", INTERNAL["X-Internal-Token"])
    for module in ("jobs", "quotes"):
        monkeypatch.setattr(f"app.routers.{module}.bump_rate_counter", lambda **_: (True, 0))


@pytest.fixture
def fake() -> FakeSupabaseClient:
    db = FakeSupabaseClient()
    db.table("service_categories").rows.extend(
        {"slug": slug, "parent_slug": parent, "name": name, "status": "published"}
        | {"show_in_customer": True, "show_in_vendor": True, "is_active": True, "sort": 0}
        for slug, parent, name in (
            ("home-services", None, "Home services"),
            ("plumbing", "home-services", "Plumbing"),
            ("electrical", "home-services", "Electrical"),
            ("beauty", None, "Beauty"),
        )
    )
    _shop(db, VENDOR, OWNER, "plumbing", "Lusaka")
    return db


def _shop(
    db: FakeSupabaseClient, vendor_id: str, owner: str, category: str, area: str | None
) -> None:
    _seed_vendor(db, vendor_id=vendor_id, owner_user_id=owner, display_name=vendor_id[:4])
    db.table("vendors").rows[-1]["slug"] = vendor_id[:4]
    _seed_service(
        db,
        service_id=f"s-{vendor_id}",
        vendor_id=vendor_id,
        category=category,
        service_area=area,  # type: ignore[arg-type]
    )


def _api(db: FakeSupabaseClient, user_id: str) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(user_id, frozenset(), "t")
    return TestClient(app, raise_server_exceptions=False)


def _job(
    db: FakeSupabaseClient,
    job_id: str,
    *,
    category: str = "home-services",
    area: str = "Lusaka",
    status: str = "open",
    customer: str = CUSTOMER,
    age_days: int = 0,
) -> None:
    created = (datetime.now(UTC) - timedelta(days=age_days)).isoformat()
    db.table("jobs").rows.append(
        {
            "id": job_id,
            "customer_id": customer,
            "category": category,
            "description": "Fix the kitchen tap",
            "status": status,
            "created_at": created,
            "updated_at": created,
        }
    )
    db.table("audit_log").rows.append(
        {
            "id": f"a-{job_id}",
            "entity_type": "job",
            "entity_id": job_id,
            "action": "job.created",
            "after": {"service_area": area},
        }
    )


def _quote(
    db: FakeSupabaseClient, job_id: str, *, vendor_id: str = VENDOR, status: str, days: int = 3
) -> None:
    db.table("job_quotes").rows.append(
        {
            "id": f"q-{job_id}-{vendor_id[:4]}",
            "job_id": job_id,
            "provider_vendor_id": vendor_id,
            "amount_ngwee": 40_000,
            "message": None,
            "status": status,
            "expires_at": (datetime.now(UTC) + timedelta(days=days)).isoformat(),
            "created_at": datetime.now(UTC).isoformat(),
        }
    )


def _post(db: FakeSupabaseClient, user_id: str = CUSTOMER, **changes: Any) -> Any:
    body = {
        "category": "home-services",
        "description": "Fix the kitchen tap please",
        "service_area": "Lusaka",
        "budget_band": "flexible",
    } | changes
    return _api(db, user_id).post("/jobs", json=body)


@pytest.mark.parametrize(
    ("offered", "wanted", "matches"),
    [
        ("Lusaka", "lusaka ", True),
        ("Lusaka, Zambia", "Woodlands, Lusaka", True),
        ("Greater Lusaka", "Lusaka", True),
        ("Kitwe and Ndola", "Ndola", True),
        (None, "Ndola", True),
        ("Nationwide", "Ndola", True),
        ("All over Zambia", "Ndola", True),
        ("Zambia", "Ndola", True),
        ("Lusaka, Zambia", "Ndola, Zambia", False),
        ("Lusaka", "Ndola", False),
        ("Romania", "Roma", False),
        ("Lusaka", "", False),
    ],
)
def test_area_rules(offered: str | None, wanted: str, matches: bool) -> None:
    assert (area_score(offered, wanted) > 0) is matches


def test_named_area_ranks_above_unstated_area() -> None:
    assert area_score("Lusaka", "Lusaka") > area_score("Lusaka, Kafue", "Lusaka")
    assert area_score("Lusaka, Kafue", "Lusaka") > area_score(None, "Lusaka")


def test_category_spellings_and_family() -> None:
    assert canonical_category("home_services") == "home-services"
    assert canonical_category("logistics") == "logistics-delivery"
    assert category_query_values(["logistics-delivery"]) == [
        "logistics",
        "logistics-delivery",
        "logistics_delivery",
    ]
    tree = CategoryTree({"home-services": None, "plumbing": "home-services", "beauty": None})
    assert tree.related("plumbing") == {"plumbing", "home-services"}
    assert tree.related("home_services") == {"plumbing", "home-services"}


def test_posted_job_reaches_listing_filed_under_a_sub_category(fake: FakeSupabaseClient) -> None:
    job = _post(fake, category="home_services").json()["job"]
    assert job["category"] == "home-services"
    assert job["category_label"] == "Home services"
    assert job["broadcast"]["matched_count"] == 1
    assert fake.table("notification_outbox").rows[0]["payload"]["category"] == "Home services"
    items = _api(fake, OWNER).get("/provider/jobs").json()["items"]
    assert [(item["id"], item["service_area"]) for item in items] == [(job["id"], "Lusaka")]


def test_blocked_or_unknown_category_is_refused(fake: FakeSupabaseClient) -> None:
    assert _post(fake, category="cleaning").status_code == 400
    assert fake.table("jobs").rows == []


def test_capped_is_reported_when_more_providers_match(fake: FakeSupabaseClient) -> None:
    fake.table("platform_config").rows.append({"key": "rfq_broadcast_cap", "value": 1})
    _shop(fake, RIVAL, RIVAL_OWNER, "home-services", "Lusaka")
    result = _post(fake).json()["job"]["broadcast"]
    assert (result["matched_count"], result["capped"]) == (1, True)


def test_service_review_stars_rank_providers(fake: FakeSupabaseClient) -> None:
    _shop(fake, RIVAL, RIVAL_OWNER, "home-services", "Lusaka")
    fake.table("service_reviews").rows.extend(
        [
            {"provider_vendor_id": RIVAL, "rating": 5, "status": "published"},
            {"provider_vendor_id": VENDOR, "rating": 5, "status": "hidden"},
        ]
    )
    matches = broadcast.match_providers(fake, category="home-services", service_area="Lusaka")
    assert [(m.vendor_id, m.average_rating) for m in matches] == [(RIVAL, 5.0), (VENDOR, None)]


def test_poster_is_not_offered_and_cannot_quote_their_own_job(fake: FakeSupabaseClient) -> None:
    job = _post(fake, user_id=OWNER).json()["job"]
    assert job["broadcast"]["no_match"] is True
    owner = _api(fake, OWNER)
    assert owner.get("/provider/jobs").json()["items"] == []
    assert owner.post(f"/jobs/{job['id']}/quotes", json={"amount_ngwee": 1000}).status_code == 403


def test_contact_details_never_reach_providers(fake: FakeSupabaseClient) -> None:
    response = _post(
        fake,
        description="Fix the tap, call 0977123456 or me@example.com",
        service_area="Lusaka 0977123456",
    )
    assert response.status_code == 200, response.text
    stored = repr([fake.table(name).rows for name in ("jobs", "audit_log", "notification_outbox")])
    assert "0977123456" not in stored
    assert "example.com" not in stored
    created = next(r for r in fake.table("audit_log").rows if r["action"] == "job.created")
    assert created["after"]["contacts_removed"] == 3
    assert created["after"]["service_area"] == "Lusaka"


def test_job_that_is_only_a_phone_number_is_refused(fake: FakeSupabaseClient) -> None:
    assert _post(fake, description="0977 123 456").status_code == 400


@pytest.mark.parametrize(("status", "days"), [("declined", 3), ("expired", -1), ("submitted", -1)])
def test_provider_can_send_a_new_price_after_a_dead_quote(
    fake: FakeSupabaseClient, status: str, days: int
) -> None:
    _job(fake, "j1", status="quoted")
    _quote(fake, "j1", status=status, days=days)
    response = _api(fake, OWNER).post("/jobs/j1/quotes", json={"amount_ngwee": 55_000})
    assert response.status_code == 200
    rows = fake.table("job_quotes").rows
    assert [(r["amount_ngwee"], r["status"]) for r in rows] == [(55_000, "submitted")]


@pytest.mark.parametrize("status", ["submitted", "accepted"])
def test_live_quote_is_not_replaced(fake: FakeSupabaseClient, status: str) -> None:
    _job(fake, "j1", status="quoted")
    _quote(fake, "j1", status=status)
    response = _api(fake, OWNER).post("/jobs/j1/quotes", json={"amount_ngwee": 55_000})
    assert response.status_code == 409
    assert fake.table("job_quotes").rows[0]["amount_ngwee"] == 40_000


def test_provider_keeps_seeing_a_job_they_quoted_after_changing_their_listing(
    fake: FakeSupabaseClient,
) -> None:
    _job(fake, "j1", status="quoted")
    _quote(fake, "j1", status="submitted")
    fake.table("services").rows[0].update(category="beauty", service_area="Ndola")
    owner = _api(fake, OWNER)
    assert [item["id"] for item in owner.get("/provider/jobs").json()["items"]] == ["j1"]
    assert len(owner.get("/jobs/j1/quotes").json()["items"]) == 1


def test_suspended_shop_is_not_offered_jobs(fake: FakeSupabaseClient) -> None:
    _job(fake, "j1")
    fake.table("vendors").rows[0]["status"] = "suspended"
    assert _api(fake, OWNER).get("/provider/jobs").json()["items"] == []


def test_jobs_page_reads_do_not_grow_with_the_number_of_jobs(
    fake: FakeSupabaseClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def reads(jobs: int) -> int:
        while len(fake.table("jobs").rows) < jobs:
            _job(fake, f"j{len(fake.table('jobs').rows)}")
        calls: list[str] = []
        original = FakeSupabaseClient.table

        def counted(self: FakeSupabaseClient, name: str) -> Any:
            calls.append(name)
            return original(self, name)

        with monkeypatch.context() as patch:
            patch.setattr(FakeSupabaseClient, "table", counted)
            items = _api(fake, OWNER).get("/provider/jobs").json()["items"]
        assert len(items) == jobs
        return len(calls)

    assert reads(2) == reads(40)


def test_quoted_job_expires_only_when_no_price_is_left(fake: FakeSupabaseClient) -> None:
    _job(fake, "dead", status="quoted", age_days=8)
    _quote(fake, "dead", status="submitted", days=-4)
    _job(fake, "live", status="quoted", age_days=8)
    _quote(fake, "live", status="declined")
    _quote(fake, "live", vendor_id=RIVAL, status="submitted")
    _job(fake, "taken", status="accepted", age_days=8)
    body = _api(fake, CUSTOMER).post("/internal/jobs/expire-tick", headers=INTERNAL).json()
    assert (body["scanned"], body["expired"], body["skipped"]) == (2, 1, 1)
    status = {row["id"]: row["status"] for row in fake.table("jobs").rows}
    assert status == {"dead": "cancelled", "live": "quoted", "taken": "accepted"}
    audit = next(r for r in fake.table("audit_log").rows if r["action"] == "job.expired")
    assert audit["before"] == {"status": "quoted"}


def test_decline_reason_does_not_pass_on_contact_details(fake: FakeSupabaseClient) -> None:
    _job(fake, "j1", status="quoted")
    _quote(fake, "j1", status="submitted")
    response = _api(fake, CUSTOMER).post(
        "/quotes/q-j1-aaaa/decline", json={"reason": "Too high, call 0977123456"}
    )
    assert response.status_code == 200
    assert "0977123456" not in fake.table("job_quotes").rows[0]["message"]


def test_provider_has_time_to_send_a_new_price_before_the_job_closes(
    fake: FakeSupabaseClient,
) -> None:
    for job_id, status, days in (("lapsed", "submitted", -1), ("declined", "declined", 2)):
        _job(fake, job_id, status="quoted", age_days=9)
        _quote(fake, job_id, status=status, days=days)
    jobs = fake.table("jobs").rows
    assert _jobs_with_live_quotes(fake, jobs, now=datetime.now(UTC)) == {"lapsed", "declined"}
    later = datetime.now(UTC) + timedelta(days=6)
    assert _jobs_with_live_quotes(fake, jobs, now=later) == set()


def test_removing_one_contact_does_not_leave_another(fake: FakeSupabaseClient) -> None:
    text = "Fix the kitchen tap, call 0977 a@b.com 123456 please"
    description = _post(fake, description=text).json()["job"]["description"]
    assert "0977" not in description and "123456" not in description


def test_replaced_price_is_kept_on_record(fake: FakeSupabaseClient) -> None:
    _job(fake, "j1")
    _quote(fake, "j1", status="declined")
    sent = _api(fake, OWNER).post("/jobs/j1/quotes", json={"amount_ngwee": 90_000})
    assert sent.status_code == 200
    audit = [r for r in fake.table("audit_log").rows if r["action"] == "quote.replaced"]
    assert audit[0]["before"]["amount_ngwee"] == 40_000
    assert audit[0]["after"]["amount_ngwee"] == 90_000


def test_expiry_does_not_end_a_price_sent_while_it_runs(
    fake: FakeSupabaseClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _job(fake, "j1", status="quoted")
    _quote(fake, "j1", status="submitted", days=-1)
    renewed = (datetime.now(UTC) + timedelta(days=7)).isoformat()
    read = quote_expiry._rows

    def read_then_requote(response: Any) -> list[dict[str, Any]]:
        rows = [dict(row) for row in read(response)]
        fake.table("job_quotes").rows[0]["expires_at"] = renewed
        return rows

    monkeypatch.setattr(quote_expiry, "_rows", read_then_requote)
    assert quote_expiry.persist_expired_submitted_quotes(fake)[0] == 0
    assert fake.table("job_quotes").rows[0]["status"] == "submitted"
