"""Admin category AI assist."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from app.main import create_app
from app.services.admin_category_ai import prompts
from app.services.categories.presentation import list_public_presentations
from fastapi.testclient import TestClient

USER_ID = "11111111-1111-1111-1111-111111111111"
TOKEN = "valid.jwt.token"
CAT_ID = "c0000001-0000-4000-8000-000000000001"


class FakeStore:
    def __init__(self) -> None:
        self.feature_flags: list[dict[str, Any]] = [{"flag": "admin_ai_assist", "enabled": True}]
        self.platform_config: list[dict[str, Any]] = [
            {"key": "admin_ai_daily_image_quota", "value": 20},
            {"key": "admin_ai_daily_text_quota", "value": 100},
            {"key": "admin_ai_monthly_cap_usd", "value": 3},
        ]
        self.categories: list[dict[str, Any]] = [
            {"id": CAT_ID, "slug": "groceries", "name": "Groceries"}
        ]
        self.presentations: list[dict[str, Any]] = [
            {
                "category_id": CAT_ID,
                "icon_public_id": None,
                "banner_public_id": None,
                "banner_title_i18n": {"en": "Staples", "bem": "Draft bem"},
                "banner_description_i18n": {"en": "Daily essentials"},
                "banner_title_native_review": {"bem": "draft"},
                "banner_description_native_review": {},
                "updated_at": "2026-11-29T12:00:00+00:00",
            }
        ]
        self.cost_log: list[dict[str, Any]] = []
        self.spend: list[dict[str, Any]] = []


class FakeQuery:
    def __init__(self, store: FakeStore, name: str) -> None:
        self._store = store
        self._name = name
        self._filters: list[tuple[str, Any]] = []
        self._insert: dict[str, Any] | None = None
        self._order: str | None = None
        self._limit: int | None = None
        self._in: tuple[str, list[Any]] | None = None

    def in_(self, key: str, values: list[Any]) -> FakeQuery:
        self._in = (key, list(values))
        return self

    def select(self, _cols: str) -> FakeQuery:
        return self

    def eq(self, key: str, value: Any) -> FakeQuery:
        self._filters.append((key, value))
        return self

    def maybe_single(self) -> FakeQuery:
        return self

    def order(self, _col: str, desc: bool = False) -> FakeQuery:
        self._order = "desc" if desc else "asc"
        return self

    def limit(self, count: int) -> FakeQuery:
        self._limit = count
        return self

    def insert(self, payload: dict[str, Any] | list[dict[str, Any]]) -> FakeQuery:
        self._insert = payload if isinstance(payload, dict) else payload[0]
        return self

    def upsert(self, payload: dict[str, Any], on_conflict: str = "") -> FakeQuery:
        self._insert = payload
        return self

    def execute(self) -> MagicMock:
        if self._name == "feature_flags":
            rows = [
                r for r in self._store.feature_flags if all(r.get(k) == v for k, v in self._filters)
            ]
            return MagicMock(data=rows[0] if rows else None)
        if self._name == "platform_config":
            rows = [
                r
                for r in self._store.platform_config
                if all(str(r.get(k)) == str(v) for k, v in self._filters)
            ]
            return MagicMock(data=rows[0] if rows else None)
        if self._name == "categories" and self._in:
            key, values = self._in
            return MagicMock(data=[r for r in self._store.categories if r.get(key) in values])
        if self._name == "categories":
            rows = [
                r for r in self._store.categories if all(r.get(k) == v for k, v in self._filters)
            ]
            return MagicMock(data=rows[0] if rows else None)
        if self._name == "category_presentations":
            rows = [
                r for r in self._store.presentations if all(r.get(k) == v for k, v in self._filters)
            ]
            if not self._filters:
                rows = list(self._store.presentations)
            return MagicMock(data=rows)
        if self._name == "admin_ai_cost_log" and self._insert:
            row = {**self._insert, "id": "log-1", "created_at": "2026-11-29T12:00:00+00:00"}
            self._store.cost_log.append(row)
            return MagicMock(data=[row])
        if self._name == "admin_ai_cost_log":
            rows = list(self._store.cost_log)
            if self._limit:
                rows = rows[: self._limit]
            return MagicMock(data=rows)
        if self._name == "admin_ai_spend_monthly" and self._insert:
            existing = next(
                (
                    r
                    for r in self._store.spend
                    if r.get("month_key") == self._insert.get("month_key")
                ),
                None,
            )
            if existing:
                existing.update(self._insert)
            else:
                self._store.spend.append(dict(self._insert))
            return MagicMock(data=[self._insert])
        if self._name == "admin_ai_spend_monthly":
            rows = [
                r
                for r in self._store.spend
                if all(str(r.get(k)) == str(v) for k, v in self._filters)
            ]
            return MagicMock(data=rows[0] if rows else None)
        return MagicMock(data=[])


class FakeServiceClient:
    def __init__(self, store: FakeStore) -> None:
        self.client = MagicMock()
        self.client.table.side_effect = lambda name: FakeQuery(store, name)
        self.client.rpc.return_value.execute.return_value = MagicMock(
            data=[{"allowed": True, "retry_after": 0}]
        )


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Generator[FakeStore, None, None]:
    fake = FakeStore()
    service_client = FakeServiceClient(fake)
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: service_client)
    monkeypatch.setattr("app.core.admin_audit.get_supabase_service_client", lambda: service_client)
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": USER_ID, "exp": 9_999_999_999},
    )
    monkeypatch.setattr(
        "app.core.auth._load_user_roles", lambda user_id, service_client: frozenset({"admin"})
    )
    yield fake


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    with TestClient(create_app(), raise_server_exceptions=False) as test_client:
        yield test_client


AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_flag_off_returns_disabled(
    client: TestClient, store: FakeStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.feature_flags[0]["enabled"] = False
    response = client.post(
        f"/admin/config/categories/ai/{CAT_ID}/suggest-copy",
        headers=AUTH,
        json={"category_name": "Groceries", "parent_name": None},
    )
    assert response.status_code == 404


def test_banner_prompt_has_no_text_rule() -> None:
    _, negative = prompts.banner_prompt(category_name="Food", parent_name=None)
    assert "text" in negative.lower()
    assert "letter" in negative.lower()


def test_public_read_hides_unreviewed_bem(store: FakeStore) -> None:
    service = FakeServiceClient(store)
    rows = list_public_presentations(service.client, use_cache=False)
    assert rows
    assert "bem" not in rows[0].banner_title_i18n
    assert rows[0].banner_title_i18n.get("en") == "Staples"


def test_suggest_copy_success(
    client: TestClient,
    store: FakeStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _fake_openrouter(**_kwargs: Any) -> tuple[dict[str, Any], str, int]:
        return (
            {"title": "Fresh groceries", "description": "Shop staples in Lusaka."},
            "gpt-test",
            120,
        )

    monkeypatch.setattr(
        "app.routers.admin_category_ai.clients.call_openrouter_json",
        AsyncMock(side_effect=_fake_openrouter),
    )
    response = client.post(
        f"/admin/config/categories/ai/{CAT_ID}/suggest-copy",
        headers=AUTH,
        json={"category_name": "Groceries", "parent_name": "Food"},
    )
    assert response.status_code == 200
    assert response.json()["title"] == "Fresh groceries"
    assert store.cost_log and store.cost_log[-1]["outcome"] == "success"


def test_suggest_failure_writes_cost_log(
    client: TestClient,
    store: FakeStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.routers.admin_category_ai.clients.call_openrouter_json",
        AsyncMock(side_effect=RuntimeError("boom")),
    )
    response = client.post(
        f"/admin/config/categories/ai/{CAT_ID}/suggest-copy",
        headers=AUTH,
        json={"category_name": "Groceries", "parent_name": None},
    )
    assert response.status_code == 502
    assert store.cost_log[-1]["outcome"] == "failure"


def test_non_admin_forbidden(
    client: TestClient, store: FakeStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "app.core.auth._load_user_roles", lambda user_id, service_client: frozenset({"vendor"})
    )
    response = client.post(
        f"/admin/config/categories/ai/{CAT_ID}/suggest-copy",
        headers=AUTH,
        json={"category_name": "Groceries", "parent_name": None},
    )
    assert response.status_code == 403


SESSION = "11111111-2222-4333-8444-555555555555"


def test_adopt_image_rejects_foreign_public_ids() -> None:
    from app.routers.admin_category_ai import AdoptImageRequest
    from pydantic import ValidationError

    ok = AdoptImageRequest(
        kind="icon",
        session_id=UUID(SESSION),
        chosen_public_id=f"categories/icons/ai_{SESSION}_0",
        other_public_ids=[f"categories/icons/ai_{SESSION}_1", f"categories/icons/ai_{SESSION}_2"],
    )
    assert len(ok.other_public_ids) == 2
    for bad in (
        "products/some-product-photo",
        f"categories/banners/ai_{SESSION}_1",
        "categories/icons/ai_99999999-2222-4333-8444-555555555555_1",
        f"categories/icons/ai_{SESSION}_1/../../x",
    ):
        with pytest.raises((ValidationError, ValueError)):
            AdoptImageRequest(
                kind="icon",
                session_id=UUID(SESSION),
                chosen_public_id=f"categories/icons/ai_{SESSION}_0",
                other_public_ids=[bad],
            )
    with pytest.raises((ValidationError, ValueError)):
        AdoptImageRequest(
            kind="icon",
            session_id=UUID(SESSION),
            chosen_public_id="categories/icons/other-asset",
        )
