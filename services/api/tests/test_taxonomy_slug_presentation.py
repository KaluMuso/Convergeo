"""Service/event category presentation rows + public cache reads."""

from __future__ import annotations

import copy
from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.core.ttl_cache import InMemoryTtlCacheStore, clear_ttl_cache_store
from app.main import create_app
from app.services.categories.presentation import list_public_slug_presentations
from fastapi.testclient import TestClient

USER_ID = "11111111-1111-1111-1111-111111111111"
TOKEN = "valid.jwt.token"
BEAUTY_SLUG = "beauty"


class FakeStore:
    def __init__(self) -> None:
        self.service_categories = [
            {
                "slug": BEAUTY_SLUG,
                "parent_slug": None,
                "name": "Beauty",
                "status": "published",
                "show_in_customer": True,
                "is_active": True,
            }
        ]
        self.event_categories: list[dict[str, Any]] = []
        self.slug_presentations: list[dict[str, Any]] = []
        self.audit_rows: list[dict[str, Any]] = []
        self.missing_slug_table = False


class FakeQuery:
    def __init__(self, store: FakeStore, name: str) -> None:
        self._store = store
        self._name = name
        self._filters: list[tuple[str, Any]] = []
        self._upsert: dict[str, Any] | None = None
        self._insert: dict[str, Any] | None = None
        self._delete = False
        self._in: tuple[str, list[str]] | None = None

    def select(self, _columns: str) -> FakeQuery:
        return self

    def eq(self, key: str, value: Any) -> FakeQuery:
        self._filters.append((key, value))
        return self

    def in_(self, key: str, values: list[Any]) -> FakeQuery:
        self._in = (key, [str(v) for v in values])
        return self

    def limit(self, _count: int) -> FakeQuery:
        return self

    def upsert(self, payload: dict[str, Any], on_conflict: str = "") -> FakeQuery:
        assert on_conflict == "umbrella,category_slug"
        self._upsert = payload
        return self

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        self._insert = payload
        return self

    def delete(self) -> FakeQuery:
        self._delete = True
        return self

    def _source(self) -> list[dict[str, Any]]:
        if self._name == "service_categories":
            return self._store.service_categories
        if self._name == "event_categories":
            return self._store.event_categories
        if self._name == "taxonomy_slug_presentations":
            return self._store.slug_presentations
        return []

    def _matches(self, row: dict[str, Any]) -> bool:
        if self._in is not None and str(row.get(self._in[0])) not in self._in[1]:
            return False
        return all(str(row.get(key)) == str(value) for key, value in self._filters)

    def execute(self) -> MagicMock:
        if self._name == "audit_log":
            assert self._insert is not None
            self._store.audit_rows.append(self._insert)
            return MagicMock(data=[{**self._insert, "id": "a" * 8}])
        if self._name == "taxonomy_slug_presentations":
            if self._store.missing_slug_table:
                raise RuntimeError("{'code': 'PGRST205', 'message': 'relation not found'}")
            if self._upsert is not None:
                row = {**self._upsert, "updated_at": "2026-11-29T18:00:00+00:00"}
                self._store.slug_presentations = [
                    r
                    for r in self._store.slug_presentations
                    if not (
                        r["umbrella"] == row["umbrella"]
                        and r["category_slug"] == row["category_slug"]
                    )
                ]
                self._store.slug_presentations.append(row)
                return MagicMock(data=[copy.deepcopy(row)])
            if self._delete:
                self._store.slug_presentations = [
                    r for r in self._store.slug_presentations if not self._matches(r)
                ]
                return MagicMock(data=[])
        rows = [copy.deepcopy(r) for r in self._source() if self._matches(r)]
        return MagicMock(data=rows)


class FakeServiceClient:
    def __init__(self, store: FakeStore) -> None:
        self.client = MagicMock()
        self.client.table.side_effect = lambda name: FakeQuery(store, name)


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Generator[FakeStore, None, None]:
    clear_ttl_cache_store()
    fake = FakeStore()
    service_client = FakeServiceClient(fake)
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: service_client)
    monkeypatch.setattr("app.core.admin_audit.get_supabase_service_client", lambda: service_client)
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": USER_ID, "exp": 9_999_999_999},
    )
    yield fake
    clear_ttl_cache_store()


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    with TestClient(create_app(), raise_server_exceptions=False) as test_client:
        yield test_client


def _as(monkeypatch: pytest.MonkeyPatch, *roles: str) -> dict[str, str]:
    monkeypatch.setattr(
        "app.core.auth._load_user_roles", lambda user_id, service_client: frozenset(roles)
    )
    return {"Authorization": f"Bearer {TOKEN}"}


def _body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "icon_public_id": "categories/icons/beauty",
        "banner_public_id": None,
        "banner_title_i18n": {"en": "Beauty services"},
        "banner_description_i18n": {},
    }
    body.update(overrides)
    return body


def test_vendor_forbidden_on_slug_presentation(
    client: TestClient, store: FakeStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _as(monkeypatch, "vendor")
    response = client.put(
        f"/admin/config/taxonomy/service/{BEAUTY_SLUG}/presentation",
        headers=headers,
        json=_body(),
    )
    assert response.status_code == 403
    assert store.slug_presentations == []


def test_admin_upsert_and_list_service_presentation(
    client: TestClient, store: FakeStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _as(monkeypatch, "admin")
    response = client.put(
        f"/admin/config/taxonomy/service/{BEAUTY_SLUG}/presentation",
        headers=headers,
        json=_body(),
    )
    assert response.status_code == 200
    assert response.json()["slug"] == BEAUTY_SLUG
    listed = client.get("/admin/config/taxonomy/service/presentations", headers=headers).json()
    assert len(listed) == 1


def test_public_read_degrades_when_table_missing(store: FakeStore) -> None:
    store.missing_slug_table = True
    service_client = FakeServiceClient(store)
    assert (
        list_public_slug_presentations(
            service_client.client, "service", store=InMemoryTtlCacheStore()
        )
        == []
    )


def test_upsert_validation_rejects_empty(
    client: TestClient, store: FakeStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _as(monkeypatch, "admin")
    response = client.put(
        f"/admin/config/taxonomy/service/{BEAUTY_SLUG}/presentation",
        headers=headers,
        json={
            "icon_public_id": None,
            "banner_public_id": None,
            "banner_title_i18n": {},
            "banner_description_i18n": {},
        },
    )
    assert response.status_code == 422


def test_cache_invalidates_after_write(
    client: TestClient, store: FakeStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _as(monkeypatch, "admin")
    store.slug_presentations = [
        {
            "umbrella": "service",
            "category_slug": BEAUTY_SLUG,
            "icon_public_id": "categories/icons/old",
            "banner_public_id": None,
            "banner_title_i18n": {"en": "Old"},
            "banner_description_i18n": {},
        }
    ]
    assert client.get("/categories/services/presentation").json()[0]["slug"] == BEAUTY_SLUG

    client.put(
        f"/admin/config/taxonomy/service/{BEAUTY_SLUG}/presentation",
        headers=headers,
        json=_body(),
    )

    rows = client.get("/categories/services/presentation").json()
    assert rows[0]["icon_public_id"] == "categories/icons/beauty"
