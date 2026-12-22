"""Pilot-hide feature flags: fail-open by default, 404 feature_disabled when OFF."""

from __future__ import annotations

import logging
from collections.abc import Generator
from typing import Any, Literal
from unittest.mock import MagicMock

import pytest
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.errors import AppError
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
from fastapi import FastAPI
from fastapi.testclient import TestClient

CUSTOMER_ID = "11111111-1111-1111-1111-111111111111"
VENDOR_ID = "22222222-2222-2222-2222-222222222222"
CUSTOMER = CurrentUser(id=CUSTOMER_ID, roles=frozenset({"customer"}), token="cust")
VENDOR = CurrentUser(id=VENDOR_ID, roles=frozenset({"vendor"}), token="vendor")


class FakeQuery:
    def __init__(self, parent: FakeTable) -> None:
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
        assert pilot_hide_enabled(store, flag) is True
    broken = Store()
    broken.client.table = MagicMock(side_effect=RuntimeError("db down"))  # type: ignore[method-assign]
    assert pilot_hide_enabled(broken, WISHLIST_FLAG) is True


def test_missing_row_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    store = Store()
    with caplog.at_level(logging.INFO):
        assert pilot_hide_enabled(store, WISHLIST_FLAG) is True
    assert any(record.msg == "pilot_hide_flag_row_missing_default_on" for record in caplog.records)


def test_explicit_enabled_true_returns_true() -> None:
    store = Store()
    _set_flag(store, WISHLIST_FLAG, enabled=True)
    assert pilot_hide_enabled(store, WISHLIST_FLAG) is True


def test_row_without_enabled_key_defaults_on() -> None:
    store = Store()
    table = store.client.tables.setdefault("feature_flags", FakeTable())
    table.rows.append({"flag": WISHLIST_FLAG})
    assert pilot_hide_enabled(store, WISHLIST_FLAG) is True


def test_explicit_off_returns_false_and_require_raises() -> None:
    store = Store()
    _set_flag(store, ASK_VERGEO_FLAG, enabled=False)
    assert pilot_hide_enabled(store, ASK_VERGEO_FLAG) is False
    with pytest.raises(AppError) as exc:
        require_pilot_hide(store, ASK_VERGEO_FLAG)
    assert exc.value.code == "feature_disabled"
    assert exc.value.http_status == 404
    assert exc.value.details.get("message_key") == "common.featureUnavailable"


@pytest.fixture
def api_client() -> Generator[tuple[TestClient, Store, FastAPI], None, None]:
    store = Store()
    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: store
    yield TestClient(app, raise_server_exceptions=False), store, app
    app.dependency_overrides.clear()


@pytest.fixture
def customer_client(
    api_client: tuple[TestClient, Store, FastAPI],
) -> Generator[tuple[TestClient, Store], None, None]:
    client, store, app = api_client
    app.dependency_overrides[get_current_user] = lambda: CUSTOMER
    yield client, store
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
def vendor_client(
    api_client: tuple[TestClient, Store, FastAPI],
) -> Generator[tuple[TestClient, Store], None, None]:
    client, store, app = api_client
    app.dependency_overrides[get_current_user] = lambda: VENDOR
    yield client, store
    app.dependency_overrides.pop(get_current_user, None)


def _request(
    client: TestClient,
    method: Literal["GET", "PUT", "POST"],
    path: str,
    *,
    json: dict[str, Any] | None = None,
) -> Any:
    if method == "GET":
        return client.get(path, headers={"Authorization": "Bearer x"})
    if method == "PUT":
        return client.put(path, headers={"Authorization": "Bearer x"}, json=json or {})
    return client.post(path, headers={"Authorization": "Bearer x"}, json=json or {})


@pytest.mark.parametrize(
    ("flag", "path"),
    [
        (ADS_FLASH_DEALS_FLAG, "/deals"),
        (ASK_VERGEO_FLAG, "/ask/quota"),
    ],
)
def test_public_endpoints_return_feature_disabled_when_flag_off(
    api_client: tuple[TestClient, Store, FastAPI], flag: str, path: str
) -> None:
    client, store, _app = api_client
    _set_flag(store, flag, enabled=False)
    response = client.get(path)
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "feature_disabled"


@pytest.mark.parametrize(
    ("flag", "method", "path", "json_body"),
    [
        (WISHLIST_FLAG, "GET", "/account/wishlist", None),
        (WISHLIST_FLAG, "PUT", "/account/wishlist", {"product_ids": []}),
        (BUSINESS_BUYERS_FLAG, "GET", "/business/status", None),
        (ASK_VERGEO_FLAG, "GET", "/me/saved-searches", None),
        (ASK_VERGEO_FLAG, "GET", "/me/listing-alerts", None),
    ],
)
def test_customer_gated_routes_feature_disabled_when_off(
    customer_client: tuple[TestClient, Store],
    flag: str,
    method: Literal["GET", "PUT", "POST"],
    path: str,
    json_body: dict[str, Any] | None,
) -> None:
    client, store = customer_client
    _set_flag(store, flag, enabled=False)
    response = _request(client, method, path, json=json_body)
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "feature_disabled"


@pytest.mark.parametrize(
    ("flag", "method", "path"),
    [
        (VENDOR_IMPORTS_FLAG, "GET", "/listings/import/template"),
        (VENDOR_COLLECTIONS_FLAG, "GET", "/vendor/collections"),
        (VENDOR_BULK_PRICE_FLAG, "POST", "/vendor/listings/bulk-price/preview"),
        (VENDOR_IMPORTS_FLAG, "GET", "/vendor/sourcing/import-requests"),
    ],
)
def test_vendor_gated_routes_feature_disabled_when_off(
    vendor_client: tuple[TestClient, Store],
    flag: str,
    method: Literal["GET", "PUT", "POST"],
    path: str,
) -> None:
    client, store = vendor_client
    _set_flag(store, flag, enabled=False)
    body = (
        {
            "listing_ids": ["00000000-0000-4000-8000-000000000001"],
            "adjustment_kind": "delta_ngwee",
            "adjustment_value": 100,
        }
        if path.endswith("/preview")
        else None
    )
    response = _request(client, method, path, json=body)
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "feature_disabled"


@pytest.mark.parametrize("flag", PILOT_HIDE_FLAGS)
def test_require_blocks_each_flag_when_off(flag: str) -> None:
    store = Store()
    _set_flag(store, flag, enabled=False)
    with pytest.raises(AppError) as exc:
        require_pilot_hide(store, flag)
    assert exc.value.code == "feature_disabled"


def test_public_pilot_hide_config_reflects_flags(
    api_client: tuple[TestClient, Store, FastAPI],
) -> None:
    client, store, _app = api_client
    _set_flag(store, WISHLIST_FLAG, enabled=False)
    _set_flag(store, ASK_VERGEO_FLAG, enabled=True)
    body = client.get("/public/config/pilot-hide").json()
    assert body["wishlist"] is False
    assert body["ask_vergeo"] is True


def test_public_pilot_hide_config_defaults_on_when_flags_missing(
    api_client: tuple[TestClient, Store, FastAPI],
) -> None:
    client, _store, _app = api_client
    body = client.get("/public/config/pilot-hide").json()
    assert all(body[name] is True for name in PILOT_HIDE_FLAGS)


def test_build_feed_page_omits_ad_slot_sections_when_include_ads_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import UTC, datetime

    from app.services.home_feed.models import FeedSectionOut
    from app.services.home_feed.resolver import build_feed_page

    catalog_sections = [
        {"section_type": "category", "id": "cat-1", "position": 0},
        {"section_type": "ad_slot", "id": "ad-1", "position": 1},
        {"section_type": "category", "id": "cat-2", "position": 2},
    ]

    def _resolve(_ctx: object, row: dict[str, object], **_k: object) -> FeedSectionOut:
        section_type = row["section_type"]
        assert isinstance(section_type, str)
        return FeedSectionOut(
            id=str(row["id"]),
            key=str(row["id"]),
            section_type=section_type,  # type: ignore[arg-type]
            layout="grid",
        )

    monkeypatch.setattr(
        "app.services.home_feed.resolver.load_sections_cached",
        lambda _client: catalog_sections,
    )
    monkeypatch.setattr(
        "app.services.home_feed.resolver.section_is_live",
        lambda _row, **_k: True,
    )
    monkeypatch.setattr(
        "app.services.home_feed.resolver.load_live_placements",
        lambda *_a, **_k: [],
    )
    monkeypatch.setattr("app.services.home_feed.resolver.resolve_section", _resolve)

    now = datetime.now(UTC)
    without_ads = build_feed_page(None, cursor=None, page_size=4, now=now, include_ads=False)
    with_ads = build_feed_page(None, cursor=None, page_size=4, now=now, include_ads=True)

    assert not any(section.section_type == "ad_slot" for section in without_ads.sections)
    assert any(section.section_type == "ad_slot" for section in with_ads.sections)