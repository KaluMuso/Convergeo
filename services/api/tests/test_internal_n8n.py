from __future__ import annotations

import os
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.main import create_app
from app.services.notifications.dedupe import enqueue_outbox_row
from fastapi.testclient import TestClient
from postgrest.exceptions import APIError

VALID_TOKEN = "dev-internal-n8n"
USER_ID = "11111111-1111-1111-1111-111111111111"
VENDOR_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
KYC_ID = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
PAYOUT_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"
LISTING_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"
ORDER_ID = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
CART_ID = "ffffffff-ffff-ffff-ffff-ffffffffffff"
FOUNDER_PHONE = "+260971234567"


class FakeQuery:
    def __init__(self, parent: FakeTable, filters: list[tuple[str, str, Any]]) -> None:
        self._parent = parent
        self._filters = filters
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None
        self._maybe_single = False
        self._pending_op: str | None = None
        self._payload: dict[str, Any] | None = None
        self._selected_columns = "*"
        self._inserted_dedupe: set[str] = set()

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        self._selected_columns = columns
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("eq", column, value))
        return self

    def in_(self, column: str, values: list[Any]) -> FakeQuery:
        self._filters.append(("in", column, values))
        return self

    def gte(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("gte", column, value))
        return self

    def lt(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("lt", column, value))
        return self

    def lte(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("lte", column, value))
        return self

    def like(self, column: str, value: str) -> FakeQuery:
        self._filters.append(("like", column, value))
        return self

    def order(self, column: str, *, desc: bool = False) -> FakeQuery:
        self._order = (column, desc)
        return self

    def limit(self, count: int) -> FakeQuery:
        self._limit = count
        return self

    def maybe_single(self) -> FakeQuery:
        self._maybe_single = True
        return self

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        self._pending_op = "insert"
        self._payload = payload
        return self

    def execute(self) -> MagicMock | None:
        if self._pending_op == "insert":
            assert isinstance(self._payload, dict)
            dedupe = self._payload.get("dedupe_key")
            if isinstance(dedupe, str) and dedupe in self._parent.store.inserted_dedupe:
                return MagicMock(data=None)
            row = dict(self._payload)
            if "id" not in row:
                row["id"] = f"{len(self._parent.rows):08x}-fake-fake-fake-fakefakefake"
            if isinstance(dedupe, str):
                self._parent.store.inserted_dedupe.add(dedupe)
            self._parent.rows.append(row)
            return MagicMock(data=[row])

        rows = self._apply_filters(self._parent.rows)
        if self._order is not None:
            column, desc = self._order
            rows = sorted(rows, key=lambda row: row.get(column, ""), reverse=desc)
        if self._limit is not None:
            rows = rows[: self._limit]
        if self._maybe_single:
            return MagicMock(data=rows[0]) if rows else None
        return MagicMock(data=rows)

    def _apply_filters(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        filtered = rows
        for op, column, value in self._filters:
            if op == "eq":
                filtered = [row for row in filtered if row.get(column) == value]
            elif op == "in":
                allowed = set(value)
                filtered = [row for row in filtered if row.get(column) in allowed]
            elif op == "gte":
                filtered = [row for row in filtered if str(row.get(column, "")) >= str(value)]
            elif op == "lt":
                filtered = [row for row in filtered if str(row.get(column, "")) < str(value)]
            elif op == "lte":
                filtered = [
                    row for row in filtered if row.get(column) is not None and row[column] <= value
                ]
            elif op == "like":
                prefix = value.rstrip("%")
                filtered = [
                    row
                    for row in filtered
                    if isinstance(row.get(column), str) and str(row[column]).startswith(prefix)
                ]
        return filtered


class FakeTable:
    def __init__(self, store: FakeSupabaseClient) -> None:
        self.store = store
        self.rows: list[dict[str, Any]] = []

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        return FakeQuery(self, []).select(columns, count=count)

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self, []).insert(payload)


class FakeSupabaseClient:
    def __init__(self) -> None:
        self.inserted_dedupe: set[str] = set()
        self.tables: dict[str, FakeTable] = {
            "kyc_records": FakeTable(self),
            "vendors": FakeTable(self),
            "profiles": FakeTable(self),
            "payouts": FakeTable(self),
            "vendor_listings": FakeTable(self),
            "platform_config": FakeTable(self),
            "orders": FakeTable(self),
            "order_events": FakeTable(self),
            "notification_outbox": FakeTable(self),
            "feature_flags": FakeTable(self),
            "carts": FakeTable(self),
            "order_items": FakeTable(self),
            "reviews": FakeTable(self),
        }

    def table(self, name: str) -> FakeTable:
        return self.tables[name]


def _stale_iso(hours: int) -> str:
    return (datetime.now(UTC) - timedelta(hours=hours)).isoformat()


def _recent_iso(hours: int) -> str:
    return (datetime.now(UTC) - timedelta(hours=hours)).isoformat()


def _seed_common(fake: FakeSupabaseClient) -> None:
    fake.tables["profiles"].rows.append(
        {
            "id": USER_ID,
            "phone": "+260971111111",
            "locale": "en",
            "display_name": "Test User",
        }
    )
    fake.tables["vendors"].rows.append(
        {
            "id": VENDOR_ID,
            "owner_user_id": USER_ID,
            "display_name": "Test Vendor",
            "slug": "test-vendor",
            "status": "pending_kyc",
        }
    )
    fake.tables["platform_config"].rows.append({"key": "low_stock_threshold", "value": 5})
    fake.tables["feature_flags"].rows.append({"flag": "abandoned_cart", "enabled": False})


def _week() -> str:
    iso = datetime.now(UTC).isocalendar()
    return f"{iso.year}W{iso.week:02d}"


def _mock_supabase(monkeypatch: pytest.MonkeyPatch, fake: FakeSupabaseClient) -> None:
    service = MagicMock()
    service.client = fake

    def _get_client() -> Generator[MagicMock, None, None]:
        yield service

    monkeypatch.setattr("app.routers.internal_n8n.get_supabase_client", _get_client)


@pytest.fixture
def fake_client() -> FakeSupabaseClient:
    return FakeSupabaseClient()


@pytest.fixture
def n8n_client(monkeypatch: pytest.MonkeyPatch, fake_client: FakeSupabaseClient) -> TestClient:
    os.environ["INTERNAL_N8N_TOKEN"] = VALID_TOKEN
    os.environ["FOUNDER_WHATSAPP_E164"] = FOUNDER_PHONE
    _mock_supabase(monkeypatch, fake_client)
    app = create_app()
    return TestClient(app, raise_server_exceptions=False)


class TestInternalTokenGuard:
    def test_missing_token_returns_401(self, n8n_client: TestClient) -> None:
        response = n8n_client.get("/internal/n8n/kyc-stalled")
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthorized"

    def test_wrong_token_returns_401(self, n8n_client: TestClient) -> None:
        response = n8n_client.get(
            "/internal/n8n/kyc-stalled",
            headers={"X-Internal-Token": "wrong-token"},
        )
        assert response.status_code == 401


class TestKycStalledEndpoint:
    def test_returns_stalled_pending_kyc(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        fake_client.tables["kyc_records"].rows.append(
            {
                "id": KYC_ID,
                "vendor_id": VENDOR_ID,
                "tier": 1,
                "status": "pending",
                "updated_at": _stale_iso(50),
            }
        )
        response = n8n_client.get(
            "/internal/n8n/kyc-stalled",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["count"] == 1
        item = body["items"][0]
        assert item["kyc_record_id"] == KYC_ID
        assert item["vendor_id"] == VENDOR_ID
        assert item["phone_e164"] == "+260971111111"
        assert item["recipient_id"] == USER_ID

    def test_excludes_recent_pending(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        fake_client.tables["kyc_records"].rows.append(
            {
                "id": KYC_ID,
                "vendor_id": VENDOR_ID,
                "tier": 1,
                "status": "pending",
                "updated_at": _recent_iso(1),
            }
        )
        response = n8n_client.get(
            "/internal/n8n/kyc-stalled",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert response.status_code == 200
        assert response.json()["count"] == 0


class TestPayoutFailuresEndpoint:
    def test_returns_recent_failed_payouts_with_founder_payload(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        fake_client.tables["payouts"].rows.append(
            {
                "id": PAYOUT_ID,
                "vendor_id": VENDOR_ID,
                "amount_ngwee": 125_000,
                "lenco_reference": "pay-test-001",
                "status": "failed",
                "updated_at": _recent_iso(2),
            }
        )
        response = n8n_client.get(
            "/internal/n8n/payout-failures",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["count"] == 1
        item = body["items"][0]
        assert item["payout_id"] == PAYOUT_ID
        assert item["amount_ngwee"] == 125_000
        assert item["lenco_reference"] == "pay-test-001"
        assert item["recipient_id"] == "founder"
        assert item["phone_e164"] == FOUNDER_PHONE
        assert item["vendor_name"] == "Test Vendor"


class TestLowStockEndpoint:
    @staticmethod
    def _add_listing(fake_client: FakeSupabaseClient, listing_id: str, qty: int) -> None:
        fake_client.tables["vendor_listings"].rows.append(
            {
                "id": listing_id,
                "vendor_id": VENDOR_ID,
                "title_override": "Low Widget",
                "stock_mode": "tracked",
                "stock_qty": qty,
                "status": "active",
            }
        )

    @pytest.mark.parametrize("response_kind", ["whole_none", "data_none"])
    def test_tick_uses_default_when_threshold_query_returns_none(
        self,
        n8n_client: TestClient,
        fake_client: FakeSupabaseClient,
        monkeypatch: pytest.MonkeyPatch,
        response_kind: str,
    ) -> None:
        """Both absent-response shapes retain the existing threshold default."""
        _seed_common(fake_client)
        fake_client.tables["platform_config"].rows.clear()
        self._add_listing(fake_client, LISTING_ID, 4)
        original_execute = FakeQuery.execute

        def execute_with_real_empty_result(query: FakeQuery) -> MagicMock | None:
            if query._parent is fake_client.tables["platform_config"] and query._maybe_single:
                return None if response_kind == "whole_none" else MagicMock(data=None)
            return original_execute(query)

        monkeypatch.setattr(FakeQuery, "execute", execute_with_real_empty_result)
        from app.routers.internal_n8n import _read_platform_config_int

        assert (
            _read_platform_config_int(MagicMock(client=fake_client), "low_stock_threshold", 5) == 5
        )
        fetched = n8n_client.get(
            "/internal/n8n/low-stock",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert fetched.status_code == 200
        assert fetched.json()["count"] == 1
        assert fetched.json()["items"][0]["threshold"] == 5
        assert fake_client.tables["notification_outbox"].rows == []
        response = n8n_client.post(
            "/internal/n8n/low-stock/tick",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert response.status_code == 200, response.text
        assert response.json()["enqueued"] == 1
        assert response.json()["items"][0]["threshold"] == 5

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (None, 5),
            (3, 3),
            ("7", 7),
            (0, 0),
            ("0", 0),
            ("invalid", 5),
            ({"ignored": True}, 5),
            (2.5, 5),
        ],
    )
    def test_threshold_default_and_valid_config_behavior(
        self, fake_client: FakeSupabaseClient, value: Any, expected: int
    ) -> None:
        from app.routers.internal_n8n import _read_platform_config_int

        fake_client.tables["platform_config"].rows.append(
            {"key": "low_stock_threshold", "value": value}
        )
        assert (
            _read_platform_config_int(MagicMock(client=fake_client), "low_stock_threshold", 5)
            == expected
        )

    def test_threshold_database_error_propagates(
        self, fake_client: FakeSupabaseClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.routers.internal_n8n import _read_platform_config_int

        def fail_query(_query: FakeQuery) -> None:
            raise APIError({"code": "42501", "message": "mock permission failure"})

        monkeypatch.setattr(FakeQuery, "execute", fail_query)
        with pytest.raises(APIError):
            _read_platform_config_int(MagicMock(client=fake_client), "low_stock_threshold", 5)

    def test_missing_config_table_fails_without_enqueuing(
        self,
        n8n_client: TestClient,
        fake_client: FakeSupabaseClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _seed_common(fake_client)
        self._add_listing(fake_client, LISTING_ID, 2)
        original_execute = FakeQuery.execute

        def execute_with_missing_table(query: FakeQuery) -> MagicMock | None:
            if query._parent is fake_client.tables["platform_config"]:
                raise APIError({"code": "42P01", "message": "relation does not exist"})
            return original_execute(query)

        monkeypatch.setattr(FakeQuery, "execute", execute_with_missing_table)
        response = n8n_client.post(
            "/internal/n8n/low-stock/tick",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert response.status_code == 500
        assert fake_client.tables["notification_outbox"].rows == []

    def test_empty_inventory_enqueues_nothing(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        response = n8n_client.post(
            "/internal/n8n/low-stock/tick",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert response.status_code == 200
        assert response.json() == {"items": [], "count": 0, "enqueued": 0, "skipped": 0}
        assert fake_client.tables["notification_outbox"].rows == []

    def test_only_quantities_at_or_below_threshold_enqueue_once(
        self,
        n8n_client: TestClient,
        fake_client: FakeSupabaseClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _seed_common(fake_client)
        self._add_listing(fake_client, LISTING_ID, 0)
        self._add_listing(fake_client, "11111111-2222-3333-4444-555555555555", 5)
        self._add_listing(fake_client, "66666666-7777-8888-9999-000000000000", 10)

        first = n8n_client.post(
            "/internal/n8n/low-stock/tick",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert first.status_code == 200
        assert first.json()["count"] == 2
        assert first.json()["enqueued"] == 2
        assert first.json()["skipped"] == 0
        assert {row["dedupe_key"] for row in fake_client.tables["notification_outbox"].rows} == {
            f"low_stock_alert:{LISTING_ID}-{_week()}:whatsapp",
            f"low_stock_alert:11111111-2222-3333-4444-555555555555-{_week()}:whatsapp",
        }

        original_execute = FakeQuery.execute

        def execute_with_unique_index(query: FakeQuery) -> MagicMock | None:
            if (
                query._parent is fake_client.tables["notification_outbox"]
                and query._pending_op == "insert"
                and query._payload is not None
                and query._payload.get("dedupe_key") in fake_client.inserted_dedupe
            ):
                raise APIError({"code": "23505", "message": "duplicate key"})
            return original_execute(query)

        monkeypatch.setattr(FakeQuery, "execute", execute_with_unique_index)
        again = n8n_client.post(
            "/internal/n8n/low-stock/tick",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert again.status_code == 200
        assert again.json()["enqueued"] == 0
        assert again.json()["skipped"] == 2
        assert len(fake_client.tables["notification_outbox"].rows) == 2

    def test_partial_enqueue_failure_recovers_on_retry(
        self,
        n8n_client: TestClient,
        fake_client: FakeSupabaseClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _seed_common(fake_client)
        self._add_listing(fake_client, LISTING_ID, 1)
        second_id = "11111111-2222-3333-4444-555555555555"
        self._add_listing(fake_client, second_id, 2)
        original_execute = FakeQuery.execute
        fail_once = True

        def execute_with_one_insert_failure(query: FakeQuery) -> MagicMock | None:
            nonlocal fail_once
            if (
                fail_once
                and query._parent is fake_client.tables["notification_outbox"]
                and query._pending_op == "insert"
                and query._payload is not None
                and query._payload.get("dedupe_key")
                == f"low_stock_alert:{second_id}-{_week()}:whatsapp"
            ):
                fail_once = False
                raise APIError({"code": "42501", "message": "mock write failure"})
            return original_execute(query)

        monkeypatch.setattr(FakeQuery, "execute", execute_with_one_insert_failure)
        first = n8n_client.post(
            "/internal/n8n/low-stock/tick",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert first.status_code == 500
        assert len(fake_client.tables["notification_outbox"].rows) == 1

        retry = n8n_client.post(
            "/internal/n8n/low-stock/tick",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert retry.status_code == 200
        assert retry.json()["enqueued"] == 1
        assert retry.json()["skipped"] == 1
        assert len(fake_client.tables["notification_outbox"].rows) == 2

    def test_returns_listings_under_threshold(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        fake_client.tables["vendor_listings"].rows.append(
            {
                "id": LISTING_ID,
                "vendor_id": VENDOR_ID,
                "title_override": "Low Widget",
                "stock_mode": "tracked",
                "stock_qty": 2,
                "status": "active",
            }
        )
        response = n8n_client.get(
            "/internal/n8n/low-stock",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["count"] == 1
        item = body["items"][0]
        assert item["listing_id"] == LISTING_ID
        assert item["stock_qty"] == 2
        assert item["threshold"] == 5
        assert item["phone_e164"] == "+260971111111"

    @pytest.mark.parametrize("value,expected", [(3, 3), ("7", 7)])
    def test_configured_threshold_overrides_default(
        self, fake_client: FakeSupabaseClient, value: int | str, expected: int
    ) -> None:
        from app.routers.internal_n8n import _read_platform_config_int

        fake_client.tables["platform_config"].rows.append(
            {"key": "low_stock_threshold", "value": value}
        )
        assert (
            _read_platform_config_int(MagicMock(client=fake_client), "low_stock_threshold", 5)
            == expected
        )

    @pytest.mark.parametrize("row", [{}, {"value": None}, {"value": "invalid"}])
    def test_invalid_threshold_uses_configured_default(
        self, fake_client: FakeSupabaseClient, row: dict[str, Any]
    ) -> None:
        from app.routers.internal_n8n import _read_platform_config_int

        fake_client.tables["platform_config"].rows.append({"key": "low_stock_threshold", **row})
        assert (
            _read_platform_config_int(MagicMock(client=fake_client), "low_stock_threshold", 5) == 5
        )

    def test_threshold_query_error_propagates(
        self, fake_client: FakeSupabaseClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.routers.internal_n8n import _read_platform_config_int

        def fail_query(_query: FakeQuery) -> None:
            raise APIError({"code": "42501", "message": "mock permission failure"})

        monkeypatch.setattr(FakeQuery, "execute", fail_query)
        with pytest.raises(APIError):
            _read_platform_config_int(MagicMock(client=fake_client), "low_stock_threshold", 5)

    def test_missing_threshold_uses_configured_default(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        fake_client.tables["platform_config"].rows.clear()
        fake_client.tables["vendor_listings"].rows.append(
            {
                "id": LISTING_ID,
                "vendor_id": VENDOR_ID,
                "title_override": "Low Widget",
                "stock_mode": "tracked",
                "stock_qty": 5,
                "status": "active",
            }
        )

        response = n8n_client.get(
            "/internal/n8n/low-stock",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert response.status_code == 200
        assert response.json()["items"][0]["threshold"] == 5


class TestReviewRequestsEndpoint:
    def test_returns_completed_orders_after_24h(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        fake_client.tables["orders"].rows.append(
            {
                "id": ORDER_ID,
                "customer_id": USER_ID,
                "vendor_id": VENDOR_ID,
                "status": "completed",
                "updated_at": _stale_iso(30),
            }
        )
        fake_client.tables["order_events"].rows.append(
            {
                "order_id": ORDER_ID,
                "to_status": "completed",
                "created_at": _stale_iso(30),
            }
        )
        response = n8n_client.get(
            "/internal/n8n/review-requests",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["count"] == 1
        item = body["items"][0]
        assert item["order_id"] == ORDER_ID
        assert item["customer_id"] == USER_ID
        assert item["vendor_name"] == "Test Vendor"

    def test_skips_already_requested(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        fake_client.tables["orders"].rows.append(
            {
                "id": ORDER_ID,
                "customer_id": USER_ID,
                "vendor_id": VENDOR_ID,
                "status": "completed",
                "updated_at": _stale_iso(30),
            }
        )
        fake_client.tables["order_events"].rows.append(
            {
                "order_id": ORDER_ID,
                "to_status": "completed",
                "created_at": _stale_iso(30),
            }
        )
        fake_client.tables["notification_outbox"].rows.append(
            {
                "dedupe_key": f"review_request:{ORDER_ID}:whatsapp",
                "channel": "whatsapp",
                "template": "review_request",
                "payload": {},
                "status": "sent",
            }
        )
        response = n8n_client.get(
            "/internal/n8n/review-requests",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert response.status_code == 200
        assert response.json()["count"] == 0


class TestAbandonedCartFlagGating:
    def test_feature_flag_query_error_propagates(
        self, fake_client: FakeSupabaseClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.routers.internal_n8n import _is_feature_flag_enabled

        def fail_query(_query: FakeQuery) -> None:
            raise APIError({"code": "42501", "message": "mock permission failure"})

        monkeypatch.setattr(FakeQuery, "execute", fail_query)
        with pytest.raises(APIError):
            _is_feature_flag_enabled(MagicMock(client=fake_client), "abandoned_cart")

    def test_missing_flag_keeps_abandoned_carts_disabled(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        fake_client.tables["feature_flags"].rows.clear()
        fake_client.tables["carts"].rows.append(
            {
                "id": CART_ID,
                "user_id": USER_ID,
                "status": "abandoned",
                "updated_at": _stale_iso(30),
            }
        )

        response = n8n_client.get(
            "/internal/n8n/abandoned-carts",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert response.status_code == 200
        assert response.json() == {"items": [], "count": 0}

    def test_returns_empty_while_flag_off(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        fake_client.tables["carts"].rows.append(
            {
                "id": CART_ID,
                "user_id": USER_ID,
                "status": "abandoned",
                "updated_at": _stale_iso(30),
            }
        )
        response = n8n_client.get(
            "/internal/n8n/abandoned-carts",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert response.status_code == 200
        assert response.json() == {"items": [], "count": 0}

    def test_returns_carts_when_flag_on(
        self,
        n8n_client: TestClient,
        fake_client: FakeSupabaseClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from app.services.analytics import funnel

        _seed_common(fake_client)
        fake_client.tables["feature_flags"].rows[0]["enabled"] = True
        monkeypatch.setattr(
            funnel,
            "list_abandoned_recovery_candidates",
            lambda: [
                {
                    "cart_id": CART_ID,
                    "recipient_id": USER_ID,
                    "locale": "en",
                    "phone_e164": "",
                    "checkout_url": "https://vergeo5.com/en/checkout",
                    "unsubscribe_url": "https://vergeo5.com/en/account/preferences",
                }
            ],
        )
        response = n8n_client.get(
            "/internal/n8n/abandoned-carts",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert response.status_code == 200
        assert response.json()["count"] == 1


class TestTickEnqueue:
    def test_low_stock_tick_isolates_insert_failure_and_retries_without_duplicates(
        self,
        n8n_client: TestClient,
        fake_client: FakeSupabaseClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from app.routers import internal_n8n

        _seed_common(fake_client)
        ids = [
            LISTING_ID,
            "dddddddd-dddd-dddd-dddd-ddddddddddee",
            "dddddddd-dddd-dddd-dddd-ddddddddddff",
        ]
        fake_client.tables["vendor_listings"].rows.extend(
            {
                "id": listing_id,
                "vendor_id": VENDOR_ID,
                "title_override": "Low Widget",
                "stock_mode": "tracked",
                "stock_qty": index + 1,
                "status": "active",
            }
            for index, listing_id in enumerate(ids)
        )
        original_enqueue = enqueue_outbox_row

        def fail_second_item(*args: Any, **kwargs: Any) -> Any:
            if kwargs["entity_id"].startswith(ids[1]):
                raise APIError({"code": "23514", "message": "mock row check failure"})
            return original_enqueue(*args, **kwargs)

        monkeypatch.setattr(internal_n8n, "enqueue_outbox_row", fail_second_item)
        response = n8n_client.post(
            "/internal/n8n/low-stock/tick", headers={"X-Internal-Token": VALID_TOKEN}
        )
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "n8n_tick_partial_failure"
        assert response.json()["error"]["details"] == {
            "count": 3,
            "enqueued": 2,
            "skipped": 0,
            "failed": 1,
        }
        outbox = fake_client.tables["notification_outbox"].rows
        assert {row["dedupe_key"] for row in outbox} == {
            f"low_stock_alert:{ids[0]}-{_week()}:whatsapp",
            f"low_stock_alert:{ids[2]}-{_week()}:whatsapp",
        }

        monkeypatch.setattr(internal_n8n, "enqueue_outbox_row", original_enqueue)
        retry = n8n_client.post(
            "/internal/n8n/low-stock/tick", headers={"X-Internal-Token": VALID_TOKEN}
        )
        assert retry.status_code == 200
        assert retry.json()["enqueued"] == 1
        assert retry.json()["skipped"] == 2
        assert len(outbox) == 3

    def test_low_stock_tick_fails_fast_on_systemic_insert_error(
        self,
        n8n_client: TestClient,
        fake_client: FakeSupabaseClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from app.routers import internal_n8n

        _seed_common(fake_client)
        ids = [
            LISTING_ID,
            "dddddddd-dddd-dddd-dddd-ddddddddddee",
            "dddddddd-dddd-dddd-dddd-ddddddddddff",
        ]
        monkeypatch.setattr(
            internal_n8n,
            "fetch_low_stock",
            lambda _client: [{"listing_id": listing_id} for listing_id in ids],
        )
        original_enqueue = enqueue_outbox_row
        attempted: list[str] = []

        def systemic_failure(*args: Any, **kwargs: Any) -> Any:
            attempted.append(kwargs["entity_id"])
            if kwargs["entity_id"].startswith(ids[1]):
                raise APIError({"code": "42501", "message": "mock permission failure"})
            return original_enqueue(*args, **kwargs)

        monkeypatch.setattr(internal_n8n, "enqueue_outbox_row", systemic_failure)
        response = n8n_client.post(
            "/internal/n8n/low-stock/tick", headers={"X-Internal-Token": VALID_TOKEN}
        )
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "n8n_tick_enqueue_failure"
        assert response.json()["error"]["details"] == {
            "count": 3,
            "enqueued": 1,
            "skipped": 0,
            "failed": 1,
            "remaining": 1,
        }
        assert attempted == ids[:2]
        assert len(fake_client.tables["notification_outbox"].rows) == 1

    def test_payout_failure_tick_enqueues_outbox(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        fake_client.tables["payouts"].rows.append(
            {
                "id": PAYOUT_ID,
                "vendor_id": VENDOR_ID,
                "amount_ngwee": 99_000,
                "lenco_reference": "pay-tick-001",
                "status": "failed",
                "updated_at": _recent_iso(1),
            }
        )
        response = n8n_client.post(
            "/internal/n8n/payout-failures/tick",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["enqueued"] == 1
        assert body["skipped"] == 0
        outbox = fake_client.tables["notification_outbox"].rows
        assert len(outbox) == 1
        assert outbox[0]["template"] == "payout_failure_alert"
        assert outbox[0]["dedupe_key"] == f"payout_failure_alert:{PAYOUT_ID}:whatsapp"

    def test_abandoned_cart_tick_enqueues_nothing_while_flag_off(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        fake_client.tables["carts"].rows.append(
            {
                "id": CART_ID,
                "user_id": USER_ID,
                "status": "abandoned",
                "updated_at": _stale_iso(30),
            }
        )
        response = n8n_client.post(
            "/internal/n8n/abandoned-carts/tick",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert response.status_code == 200
        assert response.json()["enqueued"] == 0
        assert len(fake_client.tables["notification_outbox"].rows) == 0

    def test_review_request_tick_skips_opted_out_recipient(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        fake_client.tables["profiles"].rows[0]["notif_prefs"] = {
            "whatsapp": False,
            "sms": False,
            "email": False,
        }
        fake_client.tables["orders"].rows.append(
            {
                "id": ORDER_ID,
                "customer_id": USER_ID,
                "vendor_id": VENDOR_ID,
                "status": "completed",
                "updated_at": _stale_iso(30),
            }
        )
        fake_client.tables["order_events"].rows.append(
            {
                "order_id": ORDER_ID,
                "to_status": "completed",
                "created_at": _stale_iso(30),
            }
        )
        response = n8n_client.post(
            "/internal/n8n/review-requests/tick",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["enqueued"] == 0
        assert body["skipped"] == 1
        assert len(fake_client.tables["notification_outbox"].rows) == 0

    def test_payout_failure_tick_still_enqueues_for_opted_out_vendor(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        fake_client.tables["profiles"].rows[0]["notif_prefs"] = {
            "whatsapp": False,
            "sms": False,
            "email": False,
        }
        fake_client.tables["payouts"].rows.append(
            {
                "id": PAYOUT_ID,
                "vendor_id": VENDOR_ID,
                "amount_ngwee": 99_000,
                "lenco_reference": "pay-opt-out-001",
                "status": "failed",
                "updated_at": _recent_iso(1),
            }
        )
        response = n8n_client.post(
            "/internal/n8n/payout-failures/tick",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["enqueued"] == 1
        assert body["skipped"] == 0
        assert len(fake_client.tables["notification_outbox"].rows) == 1


class TestPreferredBadgeTick:
    def test_preferred_badge_tick_idempotent_envelope(
        self,
        n8n_client: TestClient,
        fake_client: FakeSupabaseClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from app.services.kyc.badge import BadgeChange, BadgeEvaluation, BadgeMetrics

        _seed_common(fake_client)
        fake_client.tables["vendors"].rows[0]["status"] = "active"
        fake_client.tables["vendors"].rows.append(
            {
                "id": "99999999-9999-9999-9999-999999999999",
                "owner_user_id": USER_ID,
                "display_name": "Draft Vendor",
                "slug": "draft-vendor",
                "status": "draft",
            }
        )

        metrics = BadgeMetrics(
            completed_orders=20,
            average_rating=4.8,
            dispute_rate=0.0,
            cancel_rate=0.0,
        )
        evaluation = BadgeEvaluation(
            vendor_id=VENDOR_ID,
            qualifies=True,
            metrics=metrics,
            reasons=(),
        )
        change = BadgeChange(
            vendor_id=VENDOR_ID,
            previous=False,
            current=True,
            evaluation=evaluation,
        )

        class _Job:
            def __init__(self, _client: Any) -> None:
                pass

            def run(self, *, actor_id: str = "system:preferred-badge-job") -> list[Any]:
                _ = actor_id
                return [change]

        monkeypatch.setattr("app.services.kyc.badge.PreferredBadgeJob", _Job)

        response = n8n_client.post(
            "/internal/n8n/preferred-badge/tick",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["ok"] is True
        assert body["evaluated"] == 1
        assert body["changed"] == 1
        assert body["granted"] == 1
        assert body["revoked"] == 0

        class _NoopJob:
            def __init__(self, _client: Any) -> None:
                pass

            def run(self, *, actor_id: str = "system:preferred-badge-job") -> list[Any]:
                _ = actor_id
                return []

        monkeypatch.setattr("app.services.kyc.badge.PreferredBadgeJob", _NoopJob)
        again = n8n_client.post(
            "/internal/n8n/preferred-badge/tick",
            headers={"X-Internal-Token": VALID_TOKEN},
        )
        assert again.status_code == 200
        assert again.json()["changed"] == 0
        assert again.json()["granted"] == 0


class TestEmailOnlyRecipients:
    """A user without a phone still gets nudged (email reaches them while WhatsApp is off)."""

    def _no_phone(self, fake: FakeSupabaseClient) -> None:
        fake.tables["profiles"].rows[0]["phone"] = None

    def _completed_order(self, fake: FakeSupabaseClient, *, age_hours: int) -> None:
        fake.tables["orders"].rows.append(
            {
                "id": ORDER_ID,
                "customer_id": USER_ID,
                "vendor_id": VENDOR_ID,
                "status": "completed",
                "updated_at": _stale_iso(age_hours),
            }
        )
        fake.tables["order_events"].rows.append(
            {"order_id": ORDER_ID, "to_status": "completed", "created_at": _stale_iso(age_hours)}
        )

    def test_review_request_without_phone_is_enqueued(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        self._no_phone(fake_client)
        self._completed_order(fake_client, age_hours=30)
        body = n8n_client.post(
            "/internal/n8n/review-requests/tick", headers={"X-Internal-Token": VALID_TOKEN}
        ).json()
        assert (body["count"], body["enqueued"]) == (1, 1)
        assert body["items"][0]["shop_name"] == "Test Vendor"

    def test_review_request_ignores_too_new_and_too_old_orders(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        self._completed_order(fake_client, age_hours=2)
        assert (
            n8n_client.get(
                "/internal/n8n/review-requests", headers={"X-Internal-Token": VALID_TOKEN}
            ).json()["count"]
            == 0
        )
        fake_client.tables["orders"].rows.clear()
        fake_client.tables["order_events"].rows.clear()
        self._completed_order(fake_client, age_hours=24 * 20)
        assert (
            n8n_client.get(
                "/internal/n8n/review-requests", headers={"X-Internal-Token": VALID_TOKEN}
            ).json()["count"]
            == 0
        )

    def test_review_request_delay_hours_default_clamp_and_config(
        self, fake_client: FakeSupabaseClient
    ) -> None:
        from app.routers import internal_n8n as n8n

        service = MagicMock()
        service.client = fake_client
        assert n8n._review_request_delay_hours(service) == n8n.DEFAULT_REVIEW_REQUEST_DELAY_HOURS

        fake_client.tables["platform_config"].rows.append(
            {"key": "review_request_delay_hours", "value": 6}
        )
        assert n8n._review_request_delay_hours(service) == 6

        fake_client.tables["platform_config"].rows[-1]["value"] = 0
        assert n8n._review_request_delay_hours(service) == 1

        fake_client.tables["platform_config"].rows[-1]["value"] = 9999
        assert n8n._review_request_delay_hours(service) == 168

    def test_review_request_skips_orders_already_reviewed(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        self._completed_order(fake_client, age_hours=30)
        fake_client.tables["order_items"].rows.append({"id": "item-1", "order_id": ORDER_ID})
        fake_client.tables["reviews"].rows.append({"order_item_id": "item-1"})
        assert (
            n8n_client.get(
                "/internal/n8n/review-requests", headers={"X-Internal-Token": VALID_TOKEN}
            ).json()["count"]
            == 0
        )

    def test_kyc_nudge_without_phone_is_enqueued(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        self._no_phone(fake_client)
        fake_client.tables["kyc_records"].rows.append(
            {
                "id": KYC_ID,
                "vendor_id": VENDOR_ID,
                "tier": 1,
                "status": "pending",
                "created_at": _stale_iso(60),
                "updated_at": _stale_iso(60),
            }
        )
        body = n8n_client.post(
            "/internal/n8n/kyc-stalled/tick", headers={"X-Internal-Token": VALID_TOKEN}
        ).json()
        assert (body["count"], body["enqueued"]) == (1, 1)


class TestOnboardingNudges:
    def _vendor(self, fake: FakeSupabaseClient, **fields: Any) -> None:
        _seed_common(fake)
        fake.tables["vendors"].rows[0].update(
            {"created_at": _stale_iso(48), "payout_msisdn": None, **fields}
        )

    def test_unverified_vendor_gets_kyc_step_once(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        self._vendor(fake_client, status="draft")
        first = n8n_client.post(
            "/internal/n8n/onboarding-nudges/tick", headers={"X-Internal-Token": VALID_TOKEN}
        ).json()
        assert first["items"][0]["step"] == "kyc"
        assert (first["enqueued"], first["skipped"]) == (1, 0)
        again = n8n_client.post(
            "/internal/n8n/onboarding-nudges/tick", headers={"X-Internal-Token": VALID_TOKEN}
        ).json()
        assert (again["enqueued"], again["skipped"]) == (0, 1)
        key = fake_client.tables["notification_outbox"].rows[0]["dedupe_key"]
        assert key == f"vendor_onboarding_nudge:{VENDOR_ID}-kyc:whatsapp"

    def test_batch_cap_counts_stuck_vendors_not_all_candidates(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        """120 finished vendors older than one stuck vendor must not hide the stuck one."""
        self._vendor(fake_client, status="draft")
        fake_client.tables["vendors"].rows[0]["created_at"] = _stale_iso(30)
        done = fake_client.tables["vendors"].rows[0]
        for i in range(120):
            fake_client.tables["vendors"].rows.append(
                {
                    **done,
                    "id": f"00000000-0000-4000-8000-{i:012d}",
                    "status": "active",
                    "payout_msisdn": "+260971234567",
                    "created_at": _stale_iso(48 + 1),
                }
            )
            fake_client.tables["vendor_listings"].rows.append(
                {
                    "id": f"l{i}",
                    "vendor_id": f"00000000-0000-4000-8000-{i:012d}",
                    "status": "active",
                }
            )
        body = n8n_client.get(
            "/internal/n8n/onboarding-nudges", headers={"X-Internal-Token": VALID_TOKEN}
        ).json()
        assert [i["vendor_id"] for i in body["items"]] == [VENDOR_ID]

    def test_active_vendor_steps_payout_then_listing(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        self._vendor(fake_client, status="active")

        def get() -> dict[str, Any]:
            body: dict[str, Any] = n8n_client.get(
                "/internal/n8n/onboarding-nudges", headers={"X-Internal-Token": VALID_TOKEN}
            ).json()
            return body

        assert get()["items"][0]["step"] == "payout"
        fake_client.tables["vendors"].rows[0]["payout_msisdn"] = "+260971234567"
        assert get()["items"][0]["step"] == "listing"
        fake_client.tables["vendor_listings"].rows.append(
            {"id": LISTING_ID, "vendor_id": VENDOR_ID, "status": "active"}
        )
        assert get()["count"] == 0

    def test_brand_new_vendor_is_left_alone_for_24h(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        self._vendor(fake_client, status="draft", created_at=_stale_iso(3))
        assert (
            n8n_client.get(
                "/internal/n8n/onboarding-nudges", headers={"X-Internal-Token": VALID_TOKEN}
            ).json()["count"]
            == 0
        )

    def test_requires_token(self, n8n_client: TestClient) -> None:
        assert n8n_client.post("/internal/n8n/onboarding-nudges/tick").status_code == 401


class TestStaleListings:
    def test_one_row_per_vendor_weekly_dedupe(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        fake_client.tables["vendors"].rows[0]["status"] = "active"
        for index, age in enumerate((24 * 40, 24 * 45)):
            fake_client.tables["vendor_listings"].rows.append(
                {
                    "id": f"0000000{index}-0000-0000-0000-000000000000",
                    "vendor_id": VENDOR_ID,
                    "title_override": f"Item {index}",
                    "status": "active",
                    "updated_at": _stale_iso(age),
                }
            )
        fake_client.tables["vendor_listings"].rows.append(
            {
                "id": LISTING_ID,
                "vendor_id": VENDOR_ID,
                "title_override": "Fresh",
                "status": "active",
                "updated_at": _stale_iso(5),
            }
        )
        first = n8n_client.post(
            "/internal/n8n/stale-listings/tick", headers={"X-Internal-Token": VALID_TOKEN}
        ).json()
        assert first["count"] == 1
        assert first["items"][0]["stale_count"] == 2
        assert "Fresh" not in first["items"][0]["stale_titles"]
        assert first["enqueued"] == 1
        again = n8n_client.post(
            "/internal/n8n/stale-listings/tick", headers={"X-Internal-Token": VALID_TOKEN}
        ).json()
        # Already alerted this week: not selected again, so nothing is enqueued.
        assert (again["count"], again["enqueued"]) == (0, 0)

    def test_inactive_vendor_is_ignored(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)  # vendor is pending_kyc
        fake_client.tables["vendor_listings"].rows.append(
            {
                "id": LISTING_ID,
                "vendor_id": VENDOR_ID,
                "status": "active",
                "updated_at": _stale_iso(24 * 60),
            }
        )
        assert (
            n8n_client.get(
                "/internal/n8n/stale-listings", headers={"X-Internal-Token": VALID_TOKEN}
            ).json()["count"]
            == 0
        )


class TestAbandonedCartWindow:
    def test_abandoned_carts_come_from_funnel_recovery_list(
        self,
        n8n_client: TestClient,
        fake_client: FakeSupabaseClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from app.services.analytics import funnel

        _seed_common(fake_client)
        fake_client.tables["feature_flags"].rows[0]["enabled"] = True
        group_ok = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1"
        group_old = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa2"
        monkeypatch.setattr(
            funnel,
            "list_abandoned_recovery_candidates",
            lambda: [
                {
                    "cart_id": group_ok,
                    "checkout_group_id": group_ok,
                    "dedupe_entity": USER_ID,
                    "recipient_id": USER_ID,
                    "locale": "en",
                    "phone_e164": "",
                    "checkout_url": "https://vergeo5.com/en/checkout",
                    "unsubscribe_url": "https://vergeo5.com/en/account/preferences",
                }
            ],
        )
        body = n8n_client.get(
            "/internal/n8n/abandoned-carts", headers={"X-Internal-Token": VALID_TOKEN}
        ).json()
        assert [i["cart_id"] for i in body["items"]] == [group_ok]
        assert group_old not in {i["cart_id"] for i in body["items"]}


class TestStaleListingsBeyondOneBatch:
    def test_batches_past_100_vendors_and_skips_already_alerted(
        self, n8n_client: TestClient, fake_client: FakeSupabaseClient
    ) -> None:
        _seed_common(fake_client)
        fake_client.tables["profiles"].rows.clear()
        fake_client.tables["vendors"].rows.clear()
        for i in range(130):
            owner = f"00000000-0000-0000-0000-{i:012d}"
            vendor = f"10000000-0000-0000-0000-{i:012d}"
            fake_client.tables["profiles"].rows.append({"id": owner, "locale": "en"})
            fake_client.tables["vendors"].rows.append(
                {"id": vendor, "owner_user_id": owner, "display_name": f"V{i}", "status": "active"}
            )
            fake_client.tables["vendor_listings"].rows.append(
                {
                    "id": f"20000000-0000-0000-0000-{i:012d}",
                    "vendor_id": vendor,
                    "status": "active",
                    "updated_at": _stale_iso(24 * 60),
                }
            )
        first = n8n_client.post(
            "/internal/n8n/stale-listings/tick", headers={"X-Internal-Token": VALID_TOKEN}
        ).json()
        assert first["count"] == 100
        # A second run in the same week moves on to the vendors not yet alerted.
        second = n8n_client.post(
            "/internal/n8n/stale-listings/tick", headers={"X-Internal-Token": VALID_TOKEN}
        ).json()
        assert second["count"] == 30 and second["enqueued"] == 30
        ids = {i["vendor_id"] for i in first["items"]} | {i["vendor_id"] for i in second["items"]}
        assert len(ids) == 130
