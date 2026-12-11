"""AI listing assist flags: duplicate hints, pre-check review rows, failure paths."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.main import create_app
from app.services.listing_ai_assist.precheck import run_listing_precheck
from fastapi.testclient import TestClient
from tests.test_admin_category_ai import FakeQuery as _BaseQuery
from tests.test_listing_ai_assist import Store as _AssistStore

USER_ID = "11111111-1111-1111-1111-111111111111"
VENDOR_ID = "22222222-2222-2222-2222-222222222222"
LISTING_ID = "55555555-5555-4555-8555-555555555555"
PRODUCT_ID = "33333333-3333-4333-8333-333333333333"
CAT_ID = "c0000001-0000-4000-8000-000000000001"
AUTH = {"Authorization": "Bearer valid.jwt.token"}


class Store(_AssistStore):
    def __init__(self) -> None:
        super().__init__()
        self.feature_flags += [
            {"flag": "ai_catalog_duplicate_check", "enabled": True},
            {"flag": "ai_listing_precheck", "enabled": True},
        ]
        self.review_flags: list[dict[str, Any]] = []
        self.listings: list[dict[str, Any]] = [
            {
                "id": LISTING_ID,
                "vendor_id": VENDOR_ID,
                "product_id": PRODUCT_ID,
                "category_id": CAT_ID,
                "title_override": "Acme kettle",
                "description": "Steel kettle",
                "price_ngwee": 50_000,
                "compare_at_ngwee": 120_000,
                "status": "active",
            }
        ]
        self.peer_listings: list[dict[str, Any]] = [
            {"price_ngwee": 48_000},
            {"price_ngwee": 49_000},
            {"price_ngwee": 50_000},
        ]


class Query(_BaseQuery):
    def __init__(self, store: Store, name: str) -> None:
        super().__init__(store, name)
        self._s = store
        self._update: dict[str, Any] | None = None

    def update(self, payload: dict[str, Any]) -> Query:
        self._update = payload
        return self

    def neq(self, column: str, value: Any) -> Query:
        self._filters.append((column, "neq", value))
        return self

    def order(self, column: str, **kwargs: Any) -> Query:
        return self

    def execute(self) -> MagicMock:
        n = self._name
        if n == "ai_listing_review_flags":
            if self._insert:
                row = {**self._insert, "id": "77777777-7777-4777-8777-777777777777"}
                self._s.review_flags.append(row)
                return MagicMock(data=[row])
            if self._update is not None:
                for row in self._s.review_flags:
                    if row.get("status") == "open":
                        row.update(self._update)
                return MagicMock(data=self._s.review_flags[:1])
            rows = [r for r in self._s.review_flags if r.get("status") == "open"]
            return MagicMock(data=rows)
        if n == "vendor_listings":
            pairs = [
                (f[0], f[1]) if len(f) == 2 else (f[0], f[2])
                for f in self._filters
                if f
            ]
            if any(k == "id" and v == LISTING_ID for k, v in pairs):
                return MagicMock(data=self._s.listings[0])
            return MagicMock(data=self._s.peer_listings)
        if n == "products":
            return MagicMock(
                data={
                    "name": "Kettle",
                    "brand": "Acme",
                    "category_id": CAT_ID,
                }
            )
        if n == "categories":
            return MagicMock(data={"name": "Kitchen"})
        if n == "listing_images":
            return MagicMock(data=[])
        return super().execute()


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Generator[Store, None, None]:
    fake = Store()
    sc = MagicMock()
    sc.client = MagicMock()
    sc.client.table.side_effect = lambda name: Query(fake, name)

    def rpc(name: str, params: dict[str, Any] | None = None) -> MagicMock:
        if name == "catalog_duplicate_candidates":
            return MagicMock(
                execute=lambda: MagicMock(
                    data=[
                        {
                            "product_id": PRODUCT_ID,
                            "name": "Kettle XL",
                            "brand": "Acme",
                            "slug": "kettle-xl",
                            "status": "active",
                            "trgm_score": 0.6,
                            "vector_score": 0.2,
                            "combined_score": 0.42,
                        }
                    ]
                )
            )
        return MagicMock(execute=lambda: MagicMock(data=[]))

    sc.client.rpc.side_effect = rpc
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: sc)
    monkeypatch.setattr("app.core.admin_audit.get_supabase_service_client", lambda: sc)
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt", lambda t, s: {"sub": USER_ID, "exp": 9_999_999_999}
    )
    monkeypatch.setattr(
        "app.core.auth.load_admin_permissions",
        lambda user, service_client: frozenset({"products.manage"}),
    )
    from app.services.admin_category_ai.guard import clear_admin_ai_config_cache

    clear_admin_ai_config_cache()
    yield fake
    clear_admin_ai_config_cache()


def _roles(monkeypatch: pytest.MonkeyPatch, *roles: str) -> None:
    monkeypatch.setattr(
        "app.core.auth._load_user_roles", lambda user_id, service_client: frozenset(roles)
    )


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


def test_duplicate_check_flag_off_returns_empty(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "admin")
    store.feature_flags[1]["enabled"] = False
    monkeypatch.setattr(
        "app.services.listing_ai_assist.duplicate_check.fetch_query_embedding",
        AsyncMock(return_value=[0.1] * 8),
    )
    res = client.post(
        "/admin/ai-listing-assist/duplicate-check",
        headers=AUTH,
        json={"name": "Kettle", "category_id": CAT_ID},
    )
    assert res.status_code == 200
    assert res.json()["matches"] == []


def test_duplicate_check_degrades_when_embedding_fails(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "admin")
    monkeypatch.setattr(
        "app.services.listing_ai_assist.duplicate_check.fetch_query_embedding",
        AsyncMock(return_value=None),
    )
    res = client.post(
        "/admin/ai-listing-assist/duplicate-check",
        headers=AUTH,
        json={"name": "Kettle", "category_id": CAT_ID},
    )
    assert res.status_code == 200
    assert len(res.json()["matches"]) == 1
    assert res.json()["degrade_reason"]


def test_vendor_cannot_hit_admin_duplicate_check(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    monkeypatch.setattr(
        "app.core.auth.load_admin_permissions",
        lambda user, service_client: frozenset(),
    )
    res = client.post(
        "/admin/ai-listing-assist/duplicate-check",
        headers=AUTH,
        json={"name": "Kettle", "category_id": CAT_ID},
    )
    assert res.status_code in (401, 403)


@pytest.mark.asyncio
async def test_precheck_writes_flags_without_price_fields(store: Store) -> None:
    sc = MagicMock()
    sc.table.side_effect = lambda name: Query(store, name)
    await run_listing_precheck(sc, listing_id=LISTING_ID, actor_id=USER_ID)
    kinds = {row["flag_kind"] for row in store.review_flags}
    assert "fake_compare_at" in kinds
    dumped = str(store.review_flags)
    assert "price_ngwee" in dumped  # detail only
    for row in store.review_flags:
        assert "update" not in str(row).lower()


@pytest.mark.asyncio
async def test_precheck_flag_off_is_noop(store: Store) -> None:
    store.feature_flags[2]["enabled"] = False
    sc = MagicMock()
    sc.table.side_effect = lambda name: Query(store, name)
    await run_listing_precheck(sc, listing_id=LISTING_ID, actor_id=USER_ID)
    assert store.review_flags == []


def test_review_flags_list_admin_only(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.review_flags.append(
        {
            "id": "77777777-7777-4777-8777-777777777777",
            "flag_kind": "price_anomaly",
            "status": "open",
            "vendor_id": VENDOR_ID,
            "summary": ":warning: Price looks unusually high vs comparable listings",
            "detail": {},
            "created_at": "2026-12-10T10:00:00+00:00",
            "updated_at": "2026-12-10T10:00:00+00:00",
        }
    )
    _roles(monkeypatch, "admin")
    res = client.get("/admin/ai-listing-assist/review-flags", headers=AUTH)
    assert res.status_code == 200
    assert res.json()[0]["summary"].startswith(":warning:")


@pytest.mark.asyncio
async def test_model_timeout_does_not_raise(store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.services.listing_ai_assist.precheck._cloudinary_delivery_url",
        lambda _pid: "https://cdn.example/kettle.jpg",
    )
    monkeypatch.setattr(
        "app.services.listing_ai_assist.precheck.call_openrouter_chat",
        AsyncMock(side_effect=TimeoutError("timeout")),
    )

    class Q2(Query):
        def execute(self) -> MagicMock:
            if self._name == "listing_images":
                return MagicMock(data=[{"cloudinary_public_id": "kettle_1"}])
            return super().execute()

    sc = MagicMock()
    sc.table.side_effect = lambda name: Q2(store, name)
    await run_listing_precheck(sc, listing_id=LISTING_ID, actor_id=USER_ID)
    assert not any(r["flag_kind"] == "photo_mismatch" for r in store.review_flags)


def test_cap_exhausted_duplicate_still_returns_trgm(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "admin")
    from app.services.admin_category_ai.guard import current_month_key

    store.text_spend.append(
        {
            "month_key": current_month_key(),
            "total_usd_micros": 10_000_000,
            "killed_at": "2026-12-06T00:00:00+00:00",
        }
    )
    embed = AsyncMock(return_value=[0.2] * 8)
    monkeypatch.setattr(
        "app.services.listing_ai_assist.duplicate_check.fetch_query_embedding", embed
    )
    res = client.post(
        "/admin/ai-listing-assist/duplicate-check",
        headers=AUTH,
        json={"name": "Kettle", "category_id": CAT_ID},
    )
    assert res.status_code == 200
    assert res.json()["matches"]
    embed.assert_not_called()