"""Pilot-hide feature flags: fail-open by default, 404 feature_disabled when OFF."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.main import create_app
from app.services.pilot_hide import (
    ADS_FLASH_DEALS_FLAG,
    ASK_VERGEO_FLAG,
    BUSINESS_BUYERS_FLAG,
    PILOT_HIDE_FLAGS,
    VENDOR_BULK_PRICE_FLAG,
    VENDOR_COLLECTIONS_FLAG,
    VENDOR_IMPORTS_FLAG,
    WISHLIST_FLAG,
    pilot_hide_enabled,
    require_pilot_hide,
)
from app.errors import AppError
from fastapi.testclient import TestClient


class FakeQuery:
    def __init__(self, parent: "FakeTable") -> None:
        self._parent = parent
        self._eq: list[tuple[str, Any]] = []
        self._maybe_single = False

    def select(self, columns: str = "*", **_kwargs: Any) -> FakeQuery:
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self._eq.append((column, value))
        return self

    def maybe_single(self) -> FakeQuery:
        self._maybe_single = True
        return self

    def execute(self) -> MagicMock:
        rows = [
            dict(row)
            for row in self._parent.rows
            if all(row.get(c) == v for c, v in self._eq)
        ]
        if self._maybe_single:
            return MagicMock(data=rows[0] if rows else None)
        return MagicMock(data=rows)


class FakeTable:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def select(self, columns: str = "*", **kwargs: Any) -> FakeQuery:
        return FakeQuery(self).select(columns)


class FakeSupabase:
    def __init__(self) -> None:
        self.tables: dict[str, FakeTable] = {}

    def table(self, name: str) -> FakeTable:
        return self.tables.setdefault(name, FakeTable())


class Store:
    def __init__(self) -> None:
        self.client = FakeSupabase()


def _set_flag(store: Store, flag: str, *, enabled: bool) -> None:
    table = store.client.tables.setdefault("feature_flags", FakeTable())
    for row in table.rows:
        if row.get("flag") == flag:
            row["enabled"] = enabled
            return
    table.rows.append({"flag": flag, "enabled": enabled})


def test_missing_or_unreadable_row_defaults_on() -> None:
    store = Store()
    for flag in PILOT_HIDE_FLAGS:
        assert pilot_hide_enabled(store, flag) is True  # type: ignore[arg-type]
    broken = Store()
    broken.client.table = MagicMock(side_effect=RuntimeError("db down"))  # type: ignore[method-assign]
    assert pilot_hide_enabled(broken, WISHLIST_FLAG) is True  # type: ignore[arg-type]


def test_explicit_off_returns_false_and_require_raises() -> None:
    store = Store()
    _set_flag(store, ASK_VERGEO_FLAG, enabled=False)
    assert pilot_hide_enabled(store, ASK_VERGEO_FLAG) is False  # type: ignore[arg-type]
    with pytest.raises(AppError) as exc:
        require_pilot_hide(store, ASK_VERGEO_FLAG)  # type: ignore[arg-type]
    assert exc.value.code == "feature_disabled"
    assert exc.value.http_status == 404
    assert exc.value.details.get("message_key") == "common.featureUnavailable"


@pytest.fixture
def api_client() -> Generator[tuple[TestClient, Store], None, None]:
    store = Store()
    app = create_app()

    def _override() -> Store:
        return store

    from app.deps import get_supabase_client

    app.dependency_overrides[get_supabase_client] = _override
    yield TestClient(app, raise_server_exceptions=False), store
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    ("flag", "path"),
    [
        (ADS_FLASH_DEALS_FLAG, "/deals"),
        (ASK_VERGEO_FLAG, "/ask/quota"),
    ],
)
def test_public_endpoints_return_feature_disabled_when_flag_off(
    api_client: tuple[TestClient, Store], flag: str, path: str
) -> None:
    client, store = api_client
    _set_flag(store, flag, enabled=False)
    response = client.get(path)
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "feature_disabled"


@pytest.mark.parametrize("flag", PILOT_HIDE_FLAGS)
def test_require_blocks_each_flag_when_off(flag: str) -> None:
    store = Store()
    _set_flag(store, flag, enabled=False)
    with pytest.raises(AppError) as exc:
        require_pilot_hide(store, flag)  # type: ignore[arg-type]
    assert exc.value.code == "feature_disabled"


def test_public_pilot_hide_config_reflects_flags(api_client: tuple[TestClient, Store]) -> None:
    client, store = api_client
    _set_flag(store, WISHLIST_FLAG, enabled=False)
    _set_flag(store, ASK_VERGEO_FLAG, enabled=True)
    body = client.get("/public/config/pilot-hide").json()
    assert body["wishlist"] is False
    assert body["ask_vergeo"] is True


def test_flag_on_allows_public_config_defaults(api_client: tuple[TestClient, Store]) -> None:
    client, _store = api_client
    body = client.get("/public/config/pilot-hide").json()
    assert all(body[name] is True for name in PILOT_HIDE_FLAGS)