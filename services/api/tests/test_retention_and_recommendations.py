"""Recommendations, listing sorts, retention endpoints (authz failure paths), deals,
Q&A and the internal alerts tick."""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.main import create_app
from app.routers.catalog import CatalogCandidate, _sort_candidates, best_score
from app.routers.events_public import EventBrowseItem, EventOrganiserResponse, sort_events
from app.routers.internal_retention import TickResult, run_listing_alerts, run_saved_search_alerts
from app.routers.services_listings import ProviderSummary, ServiceBrowseItem, sort_services
from app.services.discovery.recommendations import (
    recommend_events,
    recommend_for_product,
    recommend_services,
)
from fastapi.testclient import TestClient
from tests.test_home_feed import FakeClient

CUSTOMER_ID = "00000000-0000-0000-0000-0000000c0001"
ADMIN_ID = "00000000-0000-0000-0000-0000000a0001"
LISTING_ID = "22222222-2222-4222-8222-222222222222"
NOW = datetime(2026, 11, 8, 12, 0, tzinfo=UTC)


def cand(
    listing_id: str,
    *,
    vendor: str,
    slug: str | None,
    path: str,
    price: int,
    rating: float = 0.0,
    reviews: int = 0,
    in_stock: bool = True,
    product_class: str = "A",
    moq: int = 1,
    preferred: bool = False,
    kyc: int | None = None,
    created_at: str = "2026-11-01T00:00:00+00:00",
) -> CatalogCandidate:
    return CatalogCandidate.model_validate(
        {
            "search_doc": {
                "entity_id": listing_id,
                "title": listing_id,
                "category_path": path,
                "price_min_ngwee": price,
                "boost_signals": {},
            },
            "listing": {
                "id": listing_id,
                "vendor_id": vendor,
                "product_id": f"p-{slug}" if slug else None,
                "condition": "new",
                "product_class": product_class,
                "stock_mode": "always_available",
                "moq": moq,
                "created_at": created_at,
            },
            "vendor": {
                "display_name": vendor,
                "slug": vendor,
                "preferred_badge": preferred,
                "kyc_tier": kyc,
            },
            "product": {"slug": slug} if slug else None,
            "image_public_id": None,
            "landmark": None,
            "rating": rating,
            "review_count": reviews,
            "in_stock": in_stock,
        }
    )


POOL = [
    cand("own", vendor="va", slug="phone-x", path="electronics/mobile-phones", price=200_000),
    cand("va-case", vendor="va", slug="case", path="electronics/phone-accessories", price=5_000),
    cand(
        "va-oos",
        vendor="va",
        slug="cable",
        path="electronics/phone-accessories",
        price=2_000,
        in_stock=False,
    ),
    cand(
        "vb-phone",
        vendor="vb",
        slug="phone-y",
        path="electronics/mobile-phones",
        price=210_000,
        rating=4.8,
        reviews=40,
    ),
    cand(
        "vc-phone",
        vendor="vc",
        slug="phone-z",
        path="electronics/mobile-phones",
        price=900_000,
        rating=4.8,
        reviews=40,
    ),
    cand(
        "vd-classb",
        vendor="vd",
        slug="phone-b",
        path="electronics/mobile-phones",
        price=200_000,
        product_class="B",
    ),
    cand("ve-laptop", vendor="ve", slug="laptop", path="electronics/laptops", price=300_000),
]


# ---------------------------------------------------------------------------
# Recommendations
# ---------------------------------------------------------------------------


def test_more_from_store_excludes_current_and_ranks_in_stock_first() -> None:
    items = recommend_for_product(FakeClient(), "phone-x", scope="store", limit=8, candidates=POOL)
    assert items is not None
    assert [item.id for item in items] == ["va-case", "va-oos"]


def test_similar_in_category_other_vendors_same_class_price_proximity() -> None:
    items = recommend_for_product(
        FakeClient(), "phone-x", scope="category", limit=8, candidates=POOL
    )
    assert items is not None
    ids = [item.id for item in items]
    assert "vd-classb" not in ids and "va-case" not in ids and "own" not in ids
    assert ids.index("vb-phone") < ids.index("vc-phone")  # closer price wins at equal rating
    assert "ve-laptop" in ids  # parent-category fallback fills the rail


def test_unknown_product_returns_none() -> None:
    assert (
        recommend_for_product(FakeClient(), "nope", scope="store", limit=4, candidates=POOL) is None
    )


def _service(
    sid: str, provider: str, category: str, price: int | None, preferred: bool = False
) -> ServiceBrowseItem:
    return ServiceBrowseItem(
        id=sid,
        slug=sid,
        title=sid,
        category=category,
        from_price_ngwee=price,
        provider=ProviderSummary(
            id=provider, slug=provider, display_name=provider, preferred_badge=preferred
        ),
    )


def test_service_recommendations_and_sort() -> None:
    from app.routers.services_listings import SERVICE_VERTICALS

    vertical = sorted(SERVICE_VERTICALS)[0]
    other = sorted(SERVICE_VERTICALS)[1]
    items = [
        _service("s1", "p1", vertical, 10_000),
        _service("s2", "p1", other, 5_000),
        _service("s3", "p2", vertical, 11_000, preferred=True),
        _service("s4", "p3", vertical, None),
    ]
    assert [s.id for s in recommend_services(items, "s1", scope="provider", limit=5) or []] == [
        "s2"
    ]
    similar = recommend_services(items, "s1", scope="category", limit=5) or []
    assert similar[0].id == "s3"
    assert recommend_services(items, "missing", scope="provider", limit=5) is None
    assert [s.id for s in sort_services(items, "price_asc")] == ["s2", "s1", "s3", "s4"]
    assert sort_services(items, "verified")[0].id == "s3"


def _event(slug: str, organiser: str, category: str, days: int, **extra: Any) -> EventBrowseItem:
    return EventBrowseItem(
        id=slug,
        slug=slug,
        title=slug,
        category=category,
        next_starts_at=NOW + timedelta(days=days),
        organiser=EventOrganiserResponse(id=organiser, slug=organiser, display_name=organiser),
        **extra,
    )


def test_event_recommendations_and_sort() -> None:
    events = [
        _event("e1", "o1", "music", 1),
        _event("e2", "o1", "sports", 3),
        _event("e3", "o2", "music", 5, spots_sold=90, min_price_ngwee=5_000),
        _event("e4", "o3", "music", 2, is_sold_out=True),
        _event("e5", "o4", "music", 4, is_free=True),
    ]
    assert [e.slug for e in recommend_events(events, "e1", scope="organiser", limit=4) or []] == [
        "e2"
    ]
    assert [e.slug for e in recommend_events(events, "e1", scope="category", limit=4) or []] == [
        "e5",
        "e3",
    ]
    assert sort_events(events, "price_asc")[0].slug == "e5"
    assert sort_events(events, "popular")[0].slug == "e3"


# ---------------------------------------------------------------------------
# Catalogue sorts
# ---------------------------------------------------------------------------


def test_catalog_sorts_verified_bundle_best_price_asc() -> None:
    pool = [
        cand("a", vendor="x", slug="a", path="p", price=300, rating=5.0, reviews=1),
        cand("b", vendor="y", slug="b", path="p", price=100, preferred=True, kyc=2),
        cand("c", vendor="z", slug="c", path="p", price=200, moq=6, rating=4.6, reviews=50),
    ]
    sort = _sort_candidates
    assert [r.listing.id for r in sort(pool, sort="price_asc", lat=None, lng=None)] == [
        "b",
        "c",
        "a",
    ]
    assert sort(pool, sort="verified", lat=None, lng=None)[0].listing.id == "b"
    assert sort(pool, sort="bundle", lat=None, lng=None)[0].listing.id == "c"
    # Damped rating: 50 reviews at 4.6 beats a single 5-star review.
    assert sort(pool, sort="best", lat=None, lng=None)[0].listing.id == "c"
    assert best_score(pool[2])[0] > best_score(pool[0])[0]


# ---------------------------------------------------------------------------
# HTTP: authz + validation
# ---------------------------------------------------------------------------


class _QaFakeClient(FakeClient):
    """FakeClient that models ``review_pending_product_question`` (one transaction)."""

    def __init__(self) -> None:
        super().__init__()
        self.fail_audit = False

    def rpc(self, name: str, params: dict[str, Any]) -> Any:
        if name == "flag_qa_item":
            return self._flag_qa_item(params)
        if name != "review_pending_product_question":
            return super().rpc(name, params)
        client = self

        class _Call:
            def execute(self) -> MagicMock:
                client.rpc_calls.append((name, params))
                rows = client.table("product_questions").rows
                row = next(
                    (
                        r
                        for r in rows
                        if r["id"] == params["p_question_id"] and r.get("status") == "pending"
                    ),
                    None,
                )
                if row is None:
                    return MagicMock(data=False)
                if client.fail_audit:
                    # The audit insert fails: the whole function rolls back, status untouched.
                    raise RuntimeError("audit insert failed")
                row["status"] = params["p_to_status"]
                client.table("audit_log").rows.append(
                    {
                        "actor": params["p_actor"],
                        "actor_roles": params["p_actor_roles"],
                        "action": params["p_action"],
                        "entity_type": "product_questions",
                        "entity_id": params["p_question_id"],
                        "before": {"status": "pending"},
                        "after": {"status": params["p_to_status"]},
                    }
                )
                return MagicMock(data=True)

        return _Call()

    def _flag_qa_item(self, params: dict[str, Any]) -> Any:
        """Models ``public.flag_qa_item``: save the person's row and count it in one step."""
        client = self

        class _Call:
            def execute(self) -> MagicMock:
                client.rpc_calls.append(("flag_qa_item", params))
                flags = client.table("qa_flags").rows
                key = (params["p_kind"], params["p_item_id"], params["p_user_id"])
                if any((f["kind"], f["item_id"], f["user_id"]) == key for f in flags):
                    return MagicMock(data=False)
                table = (
                    "product_questions" if params["p_kind"] == "questions" else "product_answers"
                )
                item = next(
                    (
                        r
                        for r in client.table(table).rows
                        if r["id"] == params["p_item_id"] and r.get("status") != "pending"
                    ),
                    None,
                )
                if item is None:
                    raise RuntimeError("qa item not found")  # the database rolls the row back
                flags.append({"kind": key[0], "item_id": key[1], "user_id": key[2]})
                item["flag_count"] = int(item.get("flag_count") or 0) + 1
                if item["flag_count"] >= params["p_hide_at"]:
                    item["status"] = "hidden"
                return MagicMock(data=True)

        return _Call()


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    client = _QaFakeClient()
    wrapper = MagicMock()
    wrapper.client = client
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: wrapper)
    monkeypatch.setattr("app.core.admin_audit.get_supabase_service_client", lambda: wrapper)
    monkeypatch.setattr("app.core.auth.get_supabase_service_client", lambda: wrapper)
    monkeypatch.setattr("app.routers.retention.build_catalog_candidates", lambda _c: POOL)
    # The migration seeds the flag OFF and King turns it on; Q&A tests run with it ON.
    client.table("feature_flags").rows.append({"flag": "product_questions", "enabled": True})
    return client


@pytest.fixture
def http(fake: FakeClient) -> Generator[TestClient, None, None]:
    with TestClient(create_app(), raise_server_exceptions=False) as client:
        yield client


def _login(monkeypatch: pytest.MonkeyPatch, user_id: str, roles: frozenset[str]) -> dict[str, str]:
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": user_id, "exp": 9_999_999_999},
    )
    monkeypatch.setattr("app.core.auth._load_user_roles", lambda _uid, _svc: roles)
    return {"Authorization": "Bearer token"}


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/me/saved-searches"),
        ("POST", "/me/saved-searches"),
        ("DELETE", f"/me/saved-searches/{LISTING_ID}"),
        ("GET", "/me/listing-alerts"),
        ("POST", "/me/listing-alerts"),
        ("GET", "/me/follows/feed"),
        ("POST", "/products/phone-x/questions"),
        ("POST", f"/questions/{LISTING_ID}/answers"),
        ("POST", f"/questions/{LISTING_ID}/review"),
        ("GET", "/vendor/product-questions"),
        ("POST", f"/qa/questions/{LISTING_ID}/flag"),
    ],
)
def test_retention_routes_require_auth(http: TestClient, method: str, path: str) -> None:
    assert http.request(method, path, json={}).status_code == 401


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/admin/flash-deals"),
        ("POST", "/admin/flash-deals"),
        ("POST", f"/admin/qa/questions/{LISTING_ID}/moderate"),
        ("GET", "/admin/qa/questions"),
    ],
)
def test_admin_retention_routes_deny_customer(
    http: TestClient, monkeypatch: pytest.MonkeyPatch, method: str, path: str
) -> None:
    assert http.request(method, path, json={}).status_code == 401
    headers = _login(monkeypatch, CUSTOMER_ID, frozenset({"customer"}))
    assert http.request(method, path, json={}, headers=headers).status_code == 403


def test_internal_tick_requires_token(http: TestClient) -> None:
    assert http.post("/internal/retention/alerts-tick").status_code == 401
    assert (
        http.post(
            "/internal/retention/alerts-tick", headers={"X-Internal-Token": "wrong"}
        ).status_code
        == 401
    )


def test_saved_search_crud_scoped_to_owner(
    http: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _login(monkeypatch, CUSTOMER_ID, frozenset({"customer"}))
    bad = http.post("/me/saved-searches", headers=headers, json={"filters": {"max_price": 10.5}})
    assert bad.status_code == 422
    unknown = http.post("/me/saved-searches", headers=headers, json={"filters": {"evil": "x"}})
    assert unknown.status_code == 422
    empty = http.post("/me/saved-searches", headers=headers, json={})
    assert empty.status_code == 422
    created = http.post(
        "/me/saved-searches",
        headers=headers,
        json={"query": "solar", "filters": {"max_price": 100000}, "alert_frequency": "weekly"},
    )
    assert created.status_code == 201, created.text
    sid = created.json()["id"]
    fake.table("saved_searches").rows.append(
        {
            "id": "33333333-3333-4333-8333-333333333333",
            "user_id": "someone-else",
            "query": "x",
            "filters": {},
            "alert_enabled": True,
            "alert_frequency": "daily",
        }
    )
    listed = http.get("/me/saved-searches", headers=headers).json()
    assert [row["id"] for row in listed] == [sid]
    other = http.patch(
        "/me/saved-searches/33333333-3333-4333-8333-333333333333",
        headers=headers,
        json={"alert_enabled": False},
    )
    assert other.status_code == 404


def test_listing_alert_validation(
    http: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _login(monkeypatch, CUSTOMER_ID, frozenset({"customer"}))
    missing = http.post(
        "/me/listing-alerts", headers=headers, json={"listing_id": LISTING_ID, "kind": "price_drop"}
    )
    assert missing.status_code == 404
    fake.table("vendor_listings").rows.append(
        {"id": LISTING_ID, "price_ngwee": 50_000, "status": "active"}
    )
    too_high = http.post(
        "/me/listing-alerts",
        headers=headers,
        json={"listing_id": LISTING_ID, "kind": "price_drop", "target_price_ngwee": 60_000},
    )
    assert too_high.status_code == 422
    ok = http.post(
        "/me/listing-alerts",
        headers=headers,
        json={"listing_id": LISTING_ID, "kind": "price_drop", "target_price_ngwee": 40_000},
    )
    assert ok.status_code == 201 and ok.json()["baseline_price_ngwee"] == 50_000
    again = http.post(
        "/me/listing-alerts", headers=headers, json={"listing_id": LISTING_ID, "kind": "price_drop"}
    )
    assert again.status_code == 201
    assert len(fake.table("listing_alert_subscriptions").rows) == 1  # upsert, not duplicate


@pytest.mark.parametrize("how", ["wholesale", "demo"])
def test_no_listing_alert_on_a_wholesale_or_demo_offer(
    http: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    headers = _login(monkeypatch, CUSTOMER_ID, frozenset({"customer"}))
    fake.table("vendor_listings").rows.append(
        {"id": LISTING_ID, "price_ngwee": 50_000, "status": "active", "wholesale": how != "demo"}
    )
    if how == "demo":
        fake.table("listing_images").rows.append(
            {"listing_id": LISTING_ID, "cloudinary_public_id": "demo/kettle"}
        )
    refused = http.post(
        "/me/listing-alerts", headers=headers, json={"listing_id": LISTING_ID, "kind": "price_drop"}
    )
    assert refused.status_code == 404
    assert fake.table("listing_alert_subscriptions").rows == []


@pytest.mark.parametrize("how", ["wholesale", "demo", "ordinary"])
def test_saved_search_alerts_ignore_wholesale_and_demo_offers(fake: FakeClient, how: str) -> None:
    fake.table("saved_searches").rows.append(
        {
            "id": "s1",
            "user_id": CUSTOMER_ID,
            "query": "",
            "filters": {},
            "alert_enabled": True,
            "alert_frequency": "daily",
        }
    )
    fake.table("search_documents").rows.append(
        {
            "entity_id": LISTING_ID,
            "entity_kind": "listing",
            "is_public": True,
            "updated_at": NOW.isoformat(),
        }
    )
    fake.table("vendor_listings").rows.append({"id": LISTING_ID, "wholesale": how == "wholesale"})
    if how == "demo":
        fake.table("listing_images").rows.append(
            {"listing_id": LISTING_ID, "cloudinary_public_id": "demo/kettle"}
        )
    result = TickResult()
    run_saved_search_alerts(fake, now=NOW, result=result)
    assert result.saved_search_enqueued == (1 if how == "ordinary" else 0)


def test_deals_only_show_when_live_price_honours_deal(http: TestClient, fake: FakeClient) -> None:
    window = {
        "starts_at": (datetime.now(UTC) - timedelta(hours=1)).isoformat(),
        "ends_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        "enabled": True,
        "position": 0,
    }
    fake.table("flash_deals").rows.extend(
        [
            {
                "id": "d1",
                "listing_id": "va-case",
                "deal_price_ngwee": 5_000,
                "reference_price_ngwee": 8_000,
                **window,
            },
            {
                "id": "d2",
                "listing_id": "vb-phone",
                "deal_price_ngwee": 150_000,
                "reference_price_ngwee": 250_000,
                **window,
            },  # live price 210k > deal → hidden
            {
                "id": "d3",
                "listing_id": "va-oos",
                "deal_price_ngwee": 2_000,
                "reference_price_ngwee": 3_000,
                **window,
            },  # out of stock → hidden
        ]
    )
    body = http.get("/deals").json()
    assert [item["deal_id"] for item in body["items"]] == ["d1"]
    assert body["items"][0]["discount_percent"] == 37


def test_admin_flash_deal_create_validates_discount(
    http: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _login(monkeypatch, ADMIN_ID, frozenset({"admin"}))
    fake.table("vendor_listings").rows.append(
        {"id": LISTING_ID, "price_ngwee": 50_000, "compare_at_ngwee": 70_000, "status": "active"}
    )
    base = {
        "listing_id": LISTING_ID,
        "starts_at": NOW.isoformat(),
        "ends_at": (NOW + timedelta(days=1)).isoformat(),
    }
    not_discount = http.post(
        "/admin/flash-deals", headers=headers, json={**base, "deal_price_ngwee": 80_000}
    )
    assert not_discount.status_code == 422
    bad_window = http.post(
        "/admin/flash-deals",
        headers=headers,
        json={**base, "deal_price_ngwee": 40_000, "ends_at": NOW.isoformat()},
    )
    assert bad_window.status_code == 422
    created = http.post(
        "/admin/flash-deals", headers=headers, json={**base, "deal_price_ngwee": 45_000}
    )
    assert created.status_code == 201, created.text
    assert created.json()["reference_price_ngwee"] == 70_000
    assert "deals.flash.create" in [row["action"] for row in fake.table("audit_log").rows]


def test_qa_flow_vendor_answer_and_auto_hide(
    http: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake.table("products").rows.append({"id": "prod-1", "slug": "phone-x", "status": "active"})
    headers = _login(monkeypatch, CUSTOMER_ID, frozenset({"customer"}))
    short = http.post("/products/phone-x/questions", headers=headers, json={"body": "hi"})
    assert short.status_code == 422
    asked = http.post(
        "/products/phone-x/questions", headers=headers, json={"body": "Does it support dual SIM?"}
    )
    assert asked.status_code == 201, asked.text
    qid = asked.json()["id"]
    assert fake.table("product_questions").rows[0]["status"] == "pending"

    vendor_user = "00000000-0000-0000-0000-0000000e0001"
    fake.table("vendors").rows.append(
        {"id": "vendor-1", "owner_user_id": vendor_user, "status": "active", "display_name": "Shop"}
    )
    fake.table("vendor_listings").rows.append(
        {"id": "l1", "vendor_id": "vendor-1", "product_id": "prod-1", "status": "active"}
    )
    vendor_headers = _login(monkeypatch, vendor_user, frozenset({"vendor"}))
    answered = http.post(
        f"/questions/{qid}/answers", headers=vendor_headers, json={"body": "Yes, dual SIM."}
    )
    assert answered.status_code == 201, answered.text
    assert answered.json()["author_role"] == "vendor"
    fake.table("product_answers").rows[0]["status"] = "published"
    # Answering a pending question approves it.
    assert fake.table("product_questions").rows[0]["status"] == "published"

    public = http.get("/products/phone-x/questions").json()
    assert public[0]["answers"][0]["vendor_name"] == "Shop"

    # One person flagging again and again counts once (#1526): the item stays visible.
    for _ in range(5):
        assert http.post(f"/qa/questions/{qid}/flag", headers=headers).status_code == 204
    assert fake.table("product_questions").rows[0]["flag_count"] == 1
    assert fake.table("product_questions").rows[0]["status"] == "published"
    assert len(fake.table("qa_flags").rows) == 1

    # Three different people reach the auto-hide threshold.
    for other in ("00000000-0000-0000-0000-0000000f0001", "00000000-0000-0000-0000-0000000f0002"):
        other_headers = _login(monkeypatch, other, frozenset({"customer"}))
        assert http.post(f"/qa/questions/{qid}/flag", headers=other_headers).status_code == 204
    assert fake.table("product_questions").rows[0]["status"] == "hidden"
    assert http.get("/products/phone-x/questions").json() == []


def _seed_pending_question(
    http: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch, text: str
) -> tuple[str, dict[str, str]]:
    fake.table("products").rows.append({"id": "prod-1", "slug": "phone-x", "status": "active"})
    fake.table("vendors").rows.append(
        {"id": "vendor-1", "owner_user_id": VENDOR_USER, "status": "active", "display_name": "Shop"}
    )
    fake.table("vendor_listings").rows.append(
        {"id": "l1", "vendor_id": "vendor-1", "product_id": "prod-1", "status": "active"}
    )
    headers = _login(monkeypatch, CUSTOMER_ID, frozenset({"customer"}))
    asked = http.post("/products/phone-x/questions", headers=headers, json={"body": text})
    assert asked.status_code == 201, asked.text
    return asked.json()["id"], headers


VENDOR_USER = "00000000-0000-0000-0000-0000000e0001"


def test_new_question_is_pending_masked_and_hidden_from_public(
    http: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _qid, _headers = _seed_pending_question(
        http, fake, monkeypatch, "Call me on 0971234567 or see example.com for more"
    )
    row = fake.table("product_questions").rows[0]
    assert row["status"] == "pending"
    assert "0971234567" not in row["body"] and "example.com" not in row["body"]
    assert http.get("/products/phone-x/questions").json() == []


def test_new_question_notifies_vendor_once_without_the_text(
    http: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    qid, _headers = _seed_pending_question(
        http, fake, monkeypatch, "Is this unlocked for all SIMs?"
    )
    [outbox] = fake.table("notification_outbox").rows
    assert outbox["template"] == "product_question_asked" and outbox["channel"] == "email"
    assert outbox["payload"]["vendor_id"] == "vendor-1"
    assert outbox["payload"]["question_id"] == qid
    assert "unlocked" not in str(outbox["payload"])


def test_customer_cannot_answer_a_pending_question(
    http: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    qid, headers = _seed_pending_question(http, fake, monkeypatch, "Is this unlocked for all SIMs?")
    res = http.post(f"/questions/{qid}/answers", headers=headers, json={"body": "Yes it is"})
    assert res.status_code == 404
    assert fake.table("product_answers").rows == []
    assert fake.table("product_questions").rows[0]["status"] == "pending"


def test_vendor_answer_is_masked_and_publishes_question(
    http: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    qid, _headers = _seed_pending_question(
        http, fake, monkeypatch, "Is this unlocked for all SIMs?"
    )
    vendor_headers = _login(monkeypatch, VENDOR_USER, frozenset({"vendor"}))
    res = http.post(
        f"/questions/{qid}/answers",
        headers=vendor_headers,
        json={"body": "Yes. WhatsApp 0971234567 or shop.co.zm/phone"},
    )
    assert res.status_code == 201, res.text
    assert "0971234567" not in fake.table("product_answers").rows[0]["body"]
    assert "shop.co.zm" not in fake.table("product_answers").rows[0]["body"]
    assert fake.table("product_questions").rows[0]["status"] == "published"


def test_vendor_can_approve_or_hide_but_other_users_cannot(
    http: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    qid, customer_headers = _seed_pending_question(
        http, fake, monkeypatch, "Is this unlocked for all SIMs?"
    )
    denied = http.post(
        f"/questions/{qid}/review", headers=customer_headers, json={"status": "published"}
    )
    assert denied.status_code == 404
    assert fake.table("product_questions").rows[0]["status"] == "pending"
    vendor_headers = _login(monkeypatch, VENDOR_USER, frozenset({"vendor"}))
    ok = http.post(f"/questions/{qid}/review", headers=vendor_headers, json={"status": "published"})
    assert ok.status_code == 200, ok.text
    assert fake.table("product_questions").rows[0]["status"] == "published"
    assert http.get("/products/phone-x/questions").json()[0]["id"] == qid


def test_product_questions_flag_off_hides_and_refuses(
    http: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    qid, headers = _seed_pending_question(http, fake, monkeypatch, "Is this unlocked for all SIMs?")
    fake.table("feature_flags").rows[0]["enabled"] = False
    assert http.get("/products/phone-x/questions").status_code == 404
    refused = http.post(
        "/products/phone-x/questions", headers=headers, json={"body": "Another question?"}
    )
    assert refused.status_code == 404
    assert len(fake.table("product_questions").rows) == 1
    # Fails closed: a missing flag row is OFF too.
    fake.table("feature_flags").rows.clear()
    assert http.get("/products/phone-x/questions").status_code == 404
    fake.table("feature_flags").rows.append({"flag": "product_questions", "enabled": True})
    assert http.get("/products/phone-x/questions").status_code == 200


def test_review_guards_and_audit(
    http: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    qid, customer_headers = _seed_pending_question(
        http, fake, monkeypatch, "Is this unlocked for all SIMs?"
    )
    other = _login(monkeypatch, "00000000-0000-0000-0000-0000000e0002", frozenset({"vendor"}))
    # Vendor with no listing on the product.
    assert (
        http.post(
            f"/questions/{qid}/review", headers=other, json={"status": "published"}
        ).status_code
        == 404
    )
    # Extra field is rejected.
    vendor = _login(monkeypatch, VENDOR_USER, frozenset({"vendor"}))
    bad = http.post(
        f"/questions/{qid}/review", headers=vendor, json={"status": "published", "x": 1}
    )
    assert bad.status_code == 422
    # A vendor may not hide.
    hide = http.post(f"/questions/{qid}/review", headers=vendor, json={"status": "hidden"})
    assert hide.status_code == 403
    assert fake.table("product_questions").rows[0]["status"] == "pending"
    # Suspended vendor cannot approve.
    fake.table("vendors").rows[0]["status"] = "suspended"
    sus = http.post(f"/questions/{qid}/review", headers=vendor, json={"status": "published"})
    assert sus.status_code == 404
    fake.table("vendors").rows[0]["status"] = "active"
    ok = http.post(f"/questions/{qid}/review", headers=vendor, json={"status": "published"})
    assert ok.status_code == 200, ok.text
    again = http.post(f"/questions/{qid}/review", headers=vendor, json={"status": "published"})
    assert again.status_code in (404, 409)
    audit = [r for r in fake.table("audit_log").rows if r["action"] == "qa.question.review"]
    assert len(audit) == 1 and audit[0]["after"] == {"status": "published"}
    assert audit[0]["actor_roles"] == ["vendor"]


def test_admin_can_hide_pending_question(
    http: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    qid, _ = _seed_pending_question(http, fake, monkeypatch, "Is this unlocked for all SIMs?")
    admin = _login(monkeypatch, "00000000-0000-0000-0000-0000000a0001", frozenset({"admin"}))
    res = http.post(f"/questions/{qid}/review", headers=admin, json={"status": "hidden"})
    assert res.status_code == 200, res.text
    assert fake.table("product_questions").rows[0]["status"] == "hidden"


def test_pending_questions_are_listed_for_vendor_and_admin_only_for_the_right_people(
    http: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    qid, customer_headers = _seed_pending_question(
        http, fake, monkeypatch, "Is this unlocked for all SIMs?"
    )
    vendor = _login(monkeypatch, VENDOR_USER, frozenset({"vendor"}))
    listed = http.get("/vendor/product-questions", headers=vendor).json()
    assert [q["id"] for q in listed] == [qid]
    other = _login(monkeypatch, "00000000-0000-0000-0000-0000000e0002", frozenset({"vendor"}))
    assert http.get("/vendor/product-questions", headers=other).json() == []
    assert http.get("/admin/qa/questions", headers=customer_headers).status_code in (401, 403)
    admin = _login(monkeypatch, "00000000-0000-0000-0000-0000000a0001", frozenset({"admin"}))
    queue = http.get("/admin/qa/questions", headers=admin)
    assert queue.status_code == 200, queue.text
    assert [q["id"] for q in queue.json()] == [qid]


def test_pending_question_cannot_be_flagged_and_answers_stay_within_limit(
    http: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    qid, customer_headers = _seed_pending_question(
        http, fake, monkeypatch, "Is this unlocked for all SIMs?"
    )
    assert http.post(f"/qa/questions/{qid}/flag", headers=customer_headers).status_code == 404
    vendor = _login(monkeypatch, VENDOR_USER, frozenset({"vendor"}))
    long_answer = ("Yes " * 240) + " call 0971234567 " + ("ok " * 30)
    res = http.post(f"/questions/{qid}/answers", headers=vendor, json={"body": long_answer[:1000]})
    assert res.status_code == 201, res.text
    assert len(fake.table("product_answers").rows[0]["body"]) <= 1000


# ---------------------------------------------------------------------------
# Internal alerts tick
# ---------------------------------------------------------------------------


def test_tick_enqueues_price_drop_and_back_in_stock_once() -> None:
    client = FakeClient()
    client.table("vendor_listings").rows.extend(
        [
            {
                "id": "l-drop",
                "price_ngwee": 40_000,
                "status": "active",
                "stock_mode": "always_available",
            },
            {
                "id": "l-stock",
                "price_ngwee": 10_000,
                "status": "active",
                "stock_mode": "tracked",
                "stock_qty": 3,
            },
            {
                "id": "l-same",
                "price_ngwee": 50_000,
                "status": "active",
                "stock_mode": "always_available",
            },
        ]
    )
    client.table("listing_alert_subscriptions").rows.extend(
        [
            {
                "id": "s1",
                "user_id": "u1",
                "listing_id": "l-drop",
                "kind": "price_drop",
                "baseline_price_ngwee": 50_000,
                "target_price_ngwee": None,
                "active": True,
            },
            {
                "id": "s2",
                "user_id": "u1",
                "listing_id": "l-stock",
                "kind": "back_in_stock",
                "baseline_price_ngwee": 10_000,
                "active": True,
            },
            {
                "id": "s3",
                "user_id": "u2",
                "listing_id": "l-same",
                "kind": "price_drop",
                "baseline_price_ngwee": 50_000,
                "active": True,
            },
        ]
    )
    result = TickResult()
    run_listing_alerts(client, now=NOW, result=result)
    assert result.price_drop_enqueued == 1 and result.back_in_stock_enqueued == 1
    outbox = client.table("notification_outbox").rows
    assert {row["template"] for row in outbox} == {"price_drop_alert", "back_in_stock_alert"}
    assert all(row["payload"]["recipient_id"] == "u1" for row in outbox)
    subs = {row["id"]: row for row in client.table("listing_alert_subscriptions").rows}
    assert subs["s1"]["baseline_price_ngwee"] == 40_000
    assert subs["s2"]["active"] is False
    # A second tick with no further change enqueues nothing new.
    second = TickResult()
    run_listing_alerts(client, now=NOW, result=second)
    assert second.price_drop_enqueued == 0 and second.back_in_stock_enqueued == 0


def test_tick_saved_search_respects_frequency() -> None:
    client = FakeClient()
    client.table("search_documents").rows.append(
        {
            "entity_id": "x",
            "entity_kind": "listing",
            "is_public": True,
            "title": "Solar panel",
            "category_path": "electronics/solar-power",
            "price_min_ngwee": 90_000,
            "updated_at": (NOW - timedelta(hours=2)).isoformat(),
        }
    )
    client.table("saved_searches").rows.extend(
        [
            {
                "id": "due",
                "user_id": "u1",
                "query": "solar",
                "filters": {"max_price": 100_000},
                "alert_enabled": True,
                "alert_frequency": "daily",
                "last_alerted_at": (NOW - timedelta(days=2)).isoformat(),
            },
            {
                "id": "recent",
                "user_id": "u2",
                "query": "solar",
                "filters": {},
                "alert_enabled": True,
                "alert_frequency": "weekly",
                "last_alerted_at": (NOW - timedelta(days=1)).isoformat(),
            },
        ]
    )
    result = TickResult()
    run_saved_search_alerts(client, now=NOW, result=result)
    assert result.saved_search_enqueued == 1
    assert client.table("notification_outbox").rows[0]["payload"]["saved_search_id"] == "due"


def test_failed_audit_leaves_question_pending(
    http: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """King's safeguard: a question leaves 'pending' only together with its audit row."""
    qid, _ = _seed_pending_question(http, fake, monkeypatch, "Does it ship to Ndola?")
    assert isinstance(fake, _QaFakeClient)
    fake.fail_audit = True
    admin = _login(monkeypatch, "00000000-0000-0000-0000-0000000a0001", frozenset({"admin"}))
    res = http.post(f"/questions/{qid}/review", headers=admin, json={"status": "published"})
    assert res.status_code >= 500
    assert fake.table("product_questions").rows[0]["status"] == "pending"
    assert not [r for r in fake.table("audit_log").rows if r["action"] == "qa.question.review"]
    fake.fail_audit = False
    ok = http.post(f"/questions/{qid}/review", headers=admin, json={"status": "published"})
    assert ok.status_code == 200, ok.text
    assert fake.table("product_questions").rows[0]["status"] == "published"
    reviews = [r for r in fake.table("audit_log").rows if r["action"] == "qa.question.review"]
    assert len(reviews) == 1


def test_answer_retry_after_failed_audit_does_not_double_insert(
    http: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """First attempt stores the answer but the audited publish fails; the retry reuses it."""
    qid, _ = _seed_pending_question(http, fake, monkeypatch, "Does it come with a charger?")
    assert isinstance(fake, _QaFakeClient)
    admin = _login(monkeypatch, "00000000-0000-0000-0000-0000000a0001", frozenset({"admin"}))
    fake.fail_audit = True
    first = http.post(f"/questions/{qid}/answers", headers=admin, json={"body": "Yes, it does."})
    assert first.status_code >= 500
    assert fake.table("product_questions").rows[0]["status"] == "pending"
    assert len(fake.table("product_answers").rows) == 1
    fake.fail_audit = False
    retry = http.post(f"/questions/{qid}/answers", headers=admin, json={"body": "Yes, it does."})
    assert retry.status_code in (200, 201), retry.text
    assert len(fake.table("product_answers").rows) == 1
    assert fake.table("product_questions").rows[0]["status"] == "published"
