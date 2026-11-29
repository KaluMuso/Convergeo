"""Admin taxonomy presentation (service/event umbrellas)."""

from __future__ import annotations

import copy
from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.main import create_app
from fastapi.testclient import TestClient
from tests.test_category_presentation import _body
from tests.test_home_feed import ADMIN_ID, _login

BEAUTY = "beauty"
MUSIC = "music"


class TaxonomyFakeStore:
    def __init__(self) -> None:
        self.service_categories = [
            {
                "slug": BEAUTY,
                "parent_slug": None,
                "name": "Beauty",
                "path": "beauty",
                "sort": 10,
                "is_active": True,
                "status": "published",
                "show_in_customer": True,
                "show_in_vendor": True,
            }
        ]
        self.event_categories = [
            {
                "slug": MUSIC,
                "parent_slug": None,
                "label_key": "events.categories.music",
                "name": "Music",
                "sort": 10,
                "status": "published",
                "show_in_customer": True,
                "show_in_vendor": True,
            }
        ]
        self.taxonomy_presentations: list[dict[str, Any]] = []
        self.audit_rows: list[dict[str, Any]] = []


class TaxonomyFakeQuery:
    def __init__(self, store: TaxonomyFakeStore, name: str) -> None:
        self._store = store
        self._name = name
        self._filters: list[tuple[str, Any]] = []
        self._upsert: dict[str, Any] | None = None
        self._insert: dict[str, Any] | None = None
        self._delete = False
        self._order: tuple[str, bool] | None = None

    def select(self, _columns: str) -> TaxonomyFakeQuery:
        return self

    def eq(self, key: str, value: Any) -> TaxonomyFakeQuery:
        self._filters.append((key, value))
        return self

    def order(self, column: str, **kwargs: Any) -> TaxonomyFakeQuery:
        self._order = (column, bool(kwargs.get("desc")))
        return self

    def limit(self, _count: int) -> TaxonomyFakeQuery:
        return self

    def upsert(self, payload: dict[str, Any], on_conflict: str = "") -> TaxonomyFakeQuery:
        assert on_conflict == "umbrella,node_id"
        self._upsert = payload
        return self

    def delete(self) -> TaxonomyFakeQuery:
        self._delete = True
        return self

    def _source(self) -> list[dict[str, Any]]:
        if self._name == "service_categories":
            return self._store.service_categories
        if self._name == "event_categories":
            return self._store.event_categories
        if self._name == "taxonomy_presentations":
            return self._store.taxonomy_presentations
        return []

    def _matches(self, row: dict[str, Any]) -> bool:
        return all(str(row.get(key)) == str(value) for key, value in self._filters)

    def insert(self, payload: dict[str, Any]) -> TaxonomyFakeQuery:
        self._insert = payload
        return self

    def execute(self) -> MagicMock:
        if self._name == "audit_log":
            if getattr(self, "_insert", None) is not None:
                self._store.audit_rows.append(self._insert)
                return MagicMock(data=[{**self._insert, "id": "a" * 8}])
            return MagicMock(data=[])
        if self._name == "taxonomy_presentations" and self._upsert is not None:
            row = {**self._upsert, "updated_at": "2026-11-29T16:00:00+00:00"}
            self._store.taxonomy_presentations = [
                r
                for r in self._store.taxonomy_presentations
                if not (
                    r.get("umbrella") == row.get("umbrella") and r.get("node_id") == row.get("node_id")
                )
            ]
            self._store.taxonomy_presentations.append(row)
            return MagicMock(data=[copy.deepcopy(row)])
        if self._name == "taxonomy_presentations" and self._delete:
            self._store.taxonomy_presentations = [
                r for r in self._store.taxonomy_presentations if not self._matches(r)
            ]
            return MagicMock(data=[])
        rows = [copy.deepcopy(r) for r in self._source() if self._matches(r)]
        if self._order:
            column, desc = self._order
            rows.sort(key=lambda r: r.get(column, 0), reverse=desc)
        return MagicMock(data=rows)


class TaxonomyFakeServiceClient:
    def __init__(self, store: TaxonomyFakeStore) -> None:
        self.client = MagicMock()
        self.client.table.side_effect = lambda name: TaxonomyFakeQuery(store, name)


@pytest.fixture
def taxonomy_client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    store = TaxonomyFakeStore()
    service_client = TaxonomyFakeServiceClient(store)
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: service_client)
    monkeypatch.setattr("app.core.admin_audit.get_supabase_service_client", lambda: service_client)
    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def test_taxonomy_presentation_crud(
    taxonomy_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _login(monkeypatch, ADMIN_ID, frozenset({"admin"}))
    listed = taxonomy_client.get(
        "/admin/config/taxonomy-presentations?umbrella=service", headers=headers
    )
    assert listed.status_code == 200
    assert listed.json() == []

    saved = taxonomy_client.put(
        f"/admin/config/taxonomy-presentations/service/{BEAUTY}",
        headers=headers,
        json=_body(),
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["slug"] == BEAUTY
    assert saved.json()["category_id"] == BEAUTY

    listed_after = taxonomy_client.get(
        "/admin/config/taxonomy-presentations?umbrella=service", headers=headers
    )
    assert len(listed_after.json()) == 1

    deleted = taxonomy_client.delete(
        f"/admin/config/taxonomy-presentations/service/{BEAUTY}", headers=headers
    )
    assert deleted.status_code == 204
    assert (
        taxonomy_client.get(
            "/admin/config/taxonomy-presentations?umbrella=service", headers=headers
        ).json()
        == []
    )


def test_taxonomy_presentation_rejects_customer(
    taxonomy_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.test_home_feed import CUSTOMER_ID

    headers = _login(monkeypatch, CUSTOMER_ID, frozenset({"customer"}))
    assert (
        taxonomy_client.put(
            f"/admin/config/taxonomy-presentations/event/{MUSIC}",
            headers=headers,
            json=_body(),
        ).status_code
        == 403
    )


def test_load_taxonomy_presentations_hides_blocked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = TaxonomyFakeStore()
    store.service_categories[0]["status"] = "blocked"
    store.taxonomy_presentations = [
        {
            "umbrella": "service",
            "node_id": BEAUTY,
            "icon_public_id": "categories/icons/x",
            "banner_public_id": None,
            "banner_title_i18n": {},
            "banner_description_i18n": {},
            "updated_at": "2026-11-29T16:00:00+00:00",
        }
    ]
    client = TaxonomyFakeServiceClient(store)
    from app.services.categories.taxonomy_presentation import load_taxonomy_presentations

    assert load_taxonomy_presentations(client.client, "service", public_only=True) == []
    assert len(load_taxonomy_presentations(client.client, "service", public_only=False)) == 1