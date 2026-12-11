"""Vendor weekly coach: flag gate, dedupe, vendor isolation, draft-only send."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from app.services.vendor_coach.period import lusaka_period_key
from app.services.vendor_coach.stats import VendorCoachStats, collect_coach_stats_for_vendors
from app.services.vendor_coach.template import render_coach_message
from fastapi.testclient import TestClient

TOKEN = "dev-internal-n8n"
VENDOR_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
VENDOR_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
OWNER_A = "11111111-1111-1111-1111-111111111111"
OWNER_B = "22222222-2222-2222-2222-222222222222"
DRAFT_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"


class _Q:
    def __init__(self, store: _Store, table: str) -> None:
        self._store = store
        self._table = table
        self._filters: list[tuple[str, str, Any]] = []
        self._limit: int | None = None
        self._order: tuple[str, bool] | None = None
        self._maybe_single = False
        self._insert: dict[str, Any] | None = None
        self._update: dict[str, Any] | None = None

    def select(self, *_cols: str) -> _Q:
        return self

    def eq(self, column: str, value: Any) -> _Q:
        self._filters.append(("eq", column, value))
        return self

    def in_(self, column: str, values: list[Any]) -> _Q:
        self._filters.append(("in", column, values))
        return self

    def gte(self, column: str, value: Any) -> _Q:
        self._filters.append(("gte", column, value))
        return self

    def order(self, column: str, *, desc: bool = False) -> _Q:
        self._order = (column, desc)
        return self

    def limit(self, count: int) -> _Q:
        self._limit = count
        return self

    def maybe_single(self) -> _Q:
        self._maybe_single = True
        return self

    def insert(self, row: dict[str, Any]) -> _Q:
        self._insert = row
        return self

    def update(self, row: dict[str, Any]) -> _Q:
        self._update = row
        return self

    def execute(self) -> MagicMock:
        if self._insert is not None:
            data = self._store.insert(self._table, self._insert)
            return MagicMock(data=data)
        if self._update is not None:
            data = self._store.update(self._table, self._filters, self._update)
            return MagicMock(data=data)
        rows = self._store.select(self._table, self._filters, self._limit, self._maybe_single)
        if self._maybe_single:
            return MagicMock(data=rows[0] if rows else None)
        return MagicMock(data=rows)


class _Store:
    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {
            "feature_flags": [
                {"flag": "vendor_coach", "enabled": False},
                {"flag": "vendor_coach_send", "enabled": False},
                {"flag": "vendor_coach_ai_polish", "enabled": False},
            ],
            "vendors": [
                {
                    "id": VENDOR_A,
                    "owner_user_id": OWNER_A,
                    "display_name": "Shop A",
                    "status": "active",
                },
                {
                    "id": VENDOR_B,
                    "owner_user_id": OWNER_B,
                    "display_name": "Shop B",
                    "status": "active",
                },
            ],
            "vendor_listings": [],
            "listing_images": [],
            "listing_analytics": [],
            "orders": [],
            "platform_config": [],
            "vendor_coach_drafts": [],
            "notification_outbox": [],
            "in_app_notifications": [],
            "profiles": [
                {
                    "id": OWNER_A,
                    "phone": "+260971111111",
                    "locale": "en",
                    "notif_prefs": {"email": True},
                },
            ],
        }

    def table(self, name: str) -> _Q:
        self.tables.setdefault(name, [])
        return _Q(self, name)

    def _match(self, row: dict[str, Any], filters: list[tuple[str, str, Any]]) -> bool:
        for kind, column, value in filters:
            if kind == "eq" and row.get(column) != value:
                return False
            if kind == "in" and row.get(column) not in value:
                return False
            if kind == "gte" and str(row.get(column) or "") < str(value):
                return False
        return True

    def select(
        self,
        table: str,
        filters: list[tuple[str, str, Any]],
        limit: int | None,
        single: bool,
    ) -> list[dict[str, Any]]:
        rows = [r for r in self.tables.get(table, []) if self._match(r, filters)]
        if limit is not None:
            rows = rows[:limit]
        return rows

    def insert(self, table: str, row: dict[str, Any]) -> list[dict[str, Any]]:
        if table == "vendor_coach_drafts":
            for existing in self.tables[table]:
                if (
                    existing["vendor_id"] == row["vendor_id"]
                    and existing["period_key"] == row["period_key"]
                ):
                    return []
        payload = dict(row)
        if "id" not in payload:
            payload["id"] = DRAFT_ID
        self.tables[table].append(payload)
        return [payload]

    def update(
        self, table: str, filters: list[tuple[str, str, Any]], patch: dict[str, Any]
    ) -> list[dict[str, Any]]:
        updated: list[dict[str, Any]] = []
        for row in self.tables.get(table, []):
            if self._match(row, filters):
                row.update(patch)
                updated.append(row)
        return updated


class _Wrapper:
    def __init__(self, store: _Store) -> None:
        self.client = store


@pytest.fixture
def coach_client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("INTERNAL_N8N_TOKEN", TOKEN)
    monkeypatch.setattr(
        "app.services.listings.demo.fetch_demo_listing_ids",
        lambda _c, ids: set(),
    )
    store = _Store()
    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: _Wrapper(store)
    with TestClient(app, raise_server_exceptions=False) as client:
        client.store = store  # type: ignore[attr-defined]
        yield client


def test_template_omits_forbidden_topics() -> None:
    stats = VendorCoachStats(
        listings_without_photos=2,
        pending_orders=1,
        top_viewed_product_title="Solar lamp",
        top_viewed_product_views=40,
    )
    subject, body = render_coach_message(shop_name="Shop A", stats=stats) or ("", "")
    assert "Convergeo" in body
    assert "price" not in body.lower()
    assert "payout" not in body.lower()
    assert subject


def test_stats_are_scoped_per_vendor(coach_client: TestClient) -> None:
    store: _Store = coach_client.store  # type: ignore[attr-defined]
    store.tables["vendor_listings"] = [
        {
            "id": "l1",
            "vendor_id": VENDOR_A,
            "title_override": "Lamp",
            "stock_mode": "tracked",
            "stock_qty": 0,
            "status": "active",
            "products": {"name": "Lamp"},
        },
        {
            "id": "l2",
            "vendor_id": VENDOR_B,
            "title_override": "Chair",
            "stock_mode": "tracked",
            "stock_qty": 5,
            "status": "active",
            "products": {"name": "Chair"},
        },
    ]
    wrapper = _Wrapper(store)
    stats = collect_coach_stats_for_vendors(
        wrapper, vendors=[row for row in store.tables["vendors"]]
    )
    assert stats[VENDOR_A].out_of_stock_listings == 1
    assert stats[VENDOR_B].out_of_stock_listings == 0


def test_tick_flag_off_writes_no_drafts(coach_client: TestClient) -> None:
    resp = coach_client.post(
        "/internal/n8n/vendor-coach/tick",
        headers={"X-Internal-Token": TOKEN},
    )
    assert resp.status_code == 200
    assert resp.json()["enabled"] is False
    store: _Store = coach_client.store  # type: ignore[attr-defined]
    assert store.tables["vendor_coach_drafts"] == []


def test_tick_dedupes_same_period(coach_client: TestClient) -> None:
    store: _Store = coach_client.store  # type: ignore[attr-defined]
    for row in store.tables["feature_flags"]:
        if row["flag"] == "vendor_coach":
            row["enabled"] = True
    store.tables["vendor_listings"] = [
        {
            "id": "l1",
            "vendor_id": VENDOR_A,
            "title_override": "Lamp",
            "stock_mode": "always_available",
            "stock_qty": 3,
            "status": "active",
            "products": {"name": "Lamp"},
        },
    ]
    store.tables["listing_images"] = [
        {"listing_id": "l1", "cloudinary_public_id": "vendors/a/lamp", "position": 0},
    ]
    store.tables["listing_analytics"] = [
        {"listing_id": "l1", "pdp_views": 12, "day": "2026-12-10"},
    ]
    first = coach_client.post(
        "/internal/n8n/vendor-coach/tick",
        headers={"X-Internal-Token": TOKEN},
    )
    second = coach_client.post(
        "/internal/n8n/vendor-coach/tick",
        headers={"X-Internal-Token": TOKEN},
    )
    assert first.json()["created"] == 1
    assert second.json()["created"] == 0
    assert len(store.tables["vendor_coach_drafts"]) == 1
    assert store.tables["vendor_coach_drafts"][0]["period_key"] == lusaka_period_key()


def test_send_helper_respects_marketing_consent(coach_client: TestClient) -> None:
    from app.services.vendor_coach.send import send_approved_coach_draft

    store: _Store = coach_client.store  # type: ignore[attr-defined]
    period = lusaka_period_key()
    draft = {
        "vendor_id": VENDOR_A,
        "owner_user_id": OWNER_A,
        "period_key": period,
        "subject": "Tips",
        "body_text": "Hi Shop A,\n\n— Convergeo",
        "stats": {"shop_name": "Shop A"},
    }
    not_sent = send_approved_coach_draft(
        _Wrapper(store),
        draft=draft,
        profile={"notif_prefs": {"email": False, "whatsapp": False, "sms": False}},
    )
    assert not_sent is False
    assert store.tables["notification_outbox"] == []

    sent = send_approved_coach_draft(
        _Wrapper(store),
        draft=draft,
        profile=store.tables["profiles"][0],
    )
    assert sent is True
    assert len(store.tables["notification_outbox"]) == 1
    assert store.tables["notification_outbox"][0]["template"] == "vendor_coach_weekly"
    assert len(store.tables["in_app_notifications"]) == 1