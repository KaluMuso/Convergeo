"""Vendor orders + payouts CSV export — authz, validation, rate limit, CSV shape."""

from __future__ import annotations

import csv
import io
from collections.abc import Generator
from datetime import UTC, date, datetime
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from app.services.vendor_exports.orders_payouts_csv import CSV_HEADERS, export_filename
from fastapi.testclient import TestClient

USER_A_ID = "11111111-1111-1111-1111-111111111111"
USER_B_ID = "22222222-2222-2222-2222-222222222222"
VENDOR_A_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
VENDOR_B_ID = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
ORDER_A_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"
ORDER_B_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"
PAYOUT_A_ID = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
PAYOUT_B_ID = "ffffffff-ffff-ffff-ffff-ffffffffffff"
TOKEN_A = "vendor-a-token"
TOKEN_B = "vendor-b-token"

FROM_DAY = "2026-06-01"
TO_DAY = "2026-06-30"


class FakeQuery:
    def __init__(self, parent: FakeTable, filters: list[tuple[str, str, Any]]) -> None:
        self._parent = parent
        self._filters = filters
        self._maybe_single = False
        self._orders: list[tuple[str, bool]] = []
        self._limit: int | None = None
        self._range: tuple[int, int] | None = None
        self._in_filters: list[tuple[str, list[Any]]] = []
        self._gte: list[tuple[str, Any]] = []
        self._lt: list[tuple[str, Any]] = []

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        _ = count
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("eq", column, value))
        return self

    def gte(self, column: str, value: Any) -> FakeQuery:
        self._gte.append((column, value))
        return self

    def lt(self, column: str, value: Any) -> FakeQuery:
        self._lt.append((column, value))
        return self

    def in_(self, column: str, values: list[Any]) -> FakeQuery:
        self._in_filters.append((column, values))
        return self

    def order(self, column: str, *, desc: bool = False) -> FakeQuery:
        self._orders.append((column, desc))
        return self

    def limit(self, count: int) -> FakeQuery:
        self._limit = count
        return self

    def range(self, start: int, end: int) -> FakeQuery:
        self._range = (start, end)
        return self

    def maybe_single(self) -> FakeQuery:
        self._maybe_single = True
        return self

    def execute(self) -> MagicMock:
        rows = self._filtered_rows()
        for column, desc in self._orders:

            def sort_key(row: dict[str, Any], *, col: str = column) -> str:
                return str(row.get(col, ""))

            rows = sorted(rows, key=sort_key, reverse=desc)
        if self._range is not None:
            start, end = self._range
            rows = rows[start : end + 1]
        if self._limit is not None:
            rows = rows[: self._limit]
        if self._maybe_single:
            return MagicMock(data=rows[0] if rows else None, count=len(rows))
        return MagicMock(data=rows, count=len(rows))

    def _filtered_rows(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for row in self._parent.rows:
            if not self._matches(row):
                continue
            rows.append(dict(row))
        return rows

    def _matches(self, row: dict[str, Any]) -> bool:
        for op, column, value in self._filters:
            if op == "eq" and row.get(column) != value:
                return False
        for column, values in self._in_filters:
            if row.get(column) not in values:
                return False
        created = row.get("created_at")
        if created is not None:
            created_dt = datetime.fromisoformat(str(created).replace("Z", "+00:00"))
            if created_dt.tzinfo is None:
                created_dt = created_dt.replace(tzinfo=UTC)
            for column, bound in self._gte:
                if column == "created_at":
                    bound_dt = datetime.fromisoformat(str(bound).replace("Z", "+00:00"))
                    if created_dt < bound_dt:
                        return False
            for column, bound in self._lt:
                if column == "created_at":
                    bound_dt = datetime.fromisoformat(str(bound).replace("Z", "+00:00"))
                    if created_dt >= bound_dt:
                        return False
        return True


class FakeTable:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        return FakeQuery(self, []).select(columns, count=count)

    def eq(self, column: str, value: Any) -> FakeQuery:
        return FakeQuery(self, []).eq(column, value)


class FakeSupabaseClient:
    def __init__(self) -> None:
        self.tables = {
            "vendors": FakeTable(),
            "orders": FakeTable(),
            "order_items": FakeTable(),
            "payouts": FakeTable(),
        }

    def table(self, name: str) -> FakeTable:
        return self.tables[name]


def _seed_vendors(fake: FakeSupabaseClient) -> None:
    fake.tables["vendors"].rows.extend(
        [
            {
                "id": VENDOR_A_ID,
                "owner_user_id": USER_A_ID,
                "status": "active",
            },
            {
                "id": VENDOR_B_ID,
                "owner_user_id": USER_B_ID,
                "status": "active",
            },
        ]
    )


def _seed_fake_rows(fake: FakeSupabaseClient) -> None:
    fake.tables["orders"].rows.append(
        {
            "id": ORDER_A_ID,
            "vendor_id": VENDOR_A_ID,
            "status": "completed",
            "fulfilment": "pickup",
            "delivery_fee_ngwee": 0,
            "created_at": "2026-06-15T10:00:00+00:00",
        }
    )
    fake.tables["orders"].rows.append(
        {
            "id": ORDER_B_ID,
            "vendor_id": VENDOR_B_ID,
            "status": "placed",
            "fulfilment": "delivery",
            "delivery_fee_ngwee": 500,
            "created_at": "2026-06-16T11:00:00+00:00",
        }
    )
    fake.tables["order_items"].rows.append(
        {
            "order_id": ORDER_A_ID,
            "qty": 2,
            "unit_price_ngwee": 12_500,
        }
    )
    fake.tables["order_items"].rows.append(
        {
            "order_id": ORDER_B_ID,
            "qty": 1,
            "unit_price_ngwee": 99_999,
        }
    )
    fake.tables["payouts"].rows.append(
        {
            "id": PAYOUT_A_ID,
            "vendor_id": VENDOR_A_ID,
            "amount_ngwee": 50_000,
            "rail": "mtn",
            "status": "paid",
            "lenco_reference": "=cmd|'/c calc'!A0",
            "created_at": "2026-06-20T08:30:00+00:00",
        }
    )
    fake.tables["payouts"].rows.append(
        {
            "id": PAYOUT_B_ID,
            "vendor_id": VENDOR_B_ID,
            "amount_ngwee": 1,
            "rail": "airtel",
            "status": "paid",
            "lenco_reference": "pay-fake-export-b",
            "created_at": "2026-06-21T09:00:00+00:00",
        }
    )


@pytest.fixture
def fake_client() -> FakeSupabaseClient:
    client = FakeSupabaseClient()
    _seed_vendors(client)
    _seed_fake_rows(client)
    return client


@pytest.fixture
def api_client(fake_client: FakeSupabaseClient) -> Generator[TestClient, None, None]:
    app = create_app()
    service_wrapper = MagicMock()
    service_wrapper.client = fake_client

    def _override() -> MagicMock:
        return service_wrapper

    app.dependency_overrides[get_supabase_client] = _override

    with patch(
        "app.core.auth.verify_supabase_jwt",
        side_effect=lambda token, settings: {
            TOKEN_A: {"sub": USER_A_ID, "exp": 9_999_999_999},
            TOKEN_B: {"sub": USER_B_ID, "exp": 9_999_999_999},
        }[token],
    ), patch(
        "app.core.auth._load_user_roles",
        side_effect=lambda user_id, service_client: (
            frozenset({"vendor"}) if user_id in {USER_A_ID, USER_B_ID} else frozenset()
        ),
    ), patch(
        "app.routers.vendor_export.bump_rate_counter",
        return_value=(True, 0),
    ):
        with TestClient(app) as client:
            yield client

    app.dependency_overrides.clear()


def _parse_csv(body: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(body)))


def _export_url(from_day: str = FROM_DAY, to_day: str = TO_DAY) -> str:
    return f"/vendor/export/orders-payouts?from={from_day}&to={to_day}"


def test_vendor_gets_only_own_rows(api_client: TestClient) -> None:
    with patch(
        "app.routers.vendor_export.validate_export_date_range",
        wraps=lambda **kwargs: None,
    ):
        response = api_client.get(
            _export_url(),
            headers={"Authorization": f"Bearer {TOKEN_A}"},
        )
    assert response.status_code == 200
    rows = _parse_csv(response.text)
    assert rows[0] == list(CSV_HEADERS)
    data_rows = rows[1:]
    record_ids = {row[1] for row in data_rows}
    assert ORDER_A_ID in record_ids
    assert PAYOUT_A_ID in record_ids
    assert ORDER_B_ID not in record_ids
    assert PAYOUT_B_ID not in record_ids


def test_second_vendor_does_not_see_vendor_a_rows(api_client: TestClient) -> None:
    with patch(
        "app.routers.vendor_export.validate_export_date_range",
        wraps=lambda **kwargs: None,
    ):
        response = api_client.get(
            _export_url(),
            headers={"Authorization": f"Bearer {TOKEN_B}"},
        )
    assert response.status_code == 200
    rows = _parse_csv(response.text)
    record_ids = {row[1] for row in rows[1:]}
    assert ORDER_A_ID not in record_ids
    assert PAYOUT_A_ID not in record_ids


def test_filename_and_headers(api_client: TestClient) -> None:
    with patch(
        "app.routers.vendor_export.validate_export_date_range",
        wraps=lambda **kwargs: None,
    ):
        response = api_client.get(
            _export_url(),
            headers={"Authorization": f"Bearer {TOKEN_A}"},
        )
    assert response.status_code == 200
    disposition = response.headers.get("content-disposition", "")
    expected = export_filename(
        from_day=date.fromisoformat(FROM_DAY),
        to_day=date.fromisoformat(TO_DAY),
    )
    assert expected in disposition
    rows = _parse_csv(response.text)
    assert rows[0] == list(CSV_HEADERS)
    order_row = next(row for row in rows[1:] if row[0] == "order")
    assert order_row[6] == "25000"
    assert order_row[7] == "K250.00"
    payout_row = next(row for row in rows[1:] if row[0] == "payout")
    assert payout_row[6] == "50000"
    assert payout_row[7] == "K500.00"
    assert payout_row[8] == "'=cmd|'/c calc'!A0"
    assert response.headers.get("cache-control") == "private, no-store"
    assert order_row[2].startswith("2026-06-15T")


def test_empty_state_returns_headers_only(
    api_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    fake_client.tables["orders"].rows.clear()
    fake_client.tables["order_items"].rows.clear()
    fake_client.tables["payouts"].rows.clear()
    with patch(
        "app.routers.vendor_export.validate_export_date_range",
        wraps=lambda **kwargs: None,
    ):
        response = api_client.get(
            _export_url(),
            headers={"Authorization": f"Bearer {TOKEN_A}"},
        )
    assert response.status_code == 200
    rows = _parse_csv(response.text)
    assert rows == [list(CSV_HEADERS)]


def test_date_validation_rejects_inverted_range(api_client: TestClient) -> None:
    response = api_client.get(
        _export_url(from_day="2026-06-30", to_day="2026-06-01"),
        headers={"Authorization": f"Bearer {TOKEN_A}"},
    )
    assert response.status_code == 400


def test_date_validation_rejects_bad_query(api_client: TestClient) -> None:
    response = api_client.get(
        "/vendor/export/orders-payouts?from=not-a-date&to=2026-06-30",
        headers={"Authorization": f"Bearer {TOKEN_A}"},
    )
    assert response.status_code == 422


def test_rate_limit_key_is_vendor_id(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[str] = []

    def _bump(**kwargs: object) -> tuple[bool, int]:
        seen.append(str(kwargs.get("key")))
        return (True, 0)

    monkeypatch.setattr("app.routers.vendor_export.bump_rate_counter", _bump)
    with patch(
        "app.routers.vendor_export.validate_export_date_range",
        wraps=lambda **kwargs: None,
    ):
        response = api_client.get(
            _export_url(),
            headers={"Authorization": f"Bearer {TOKEN_A}"},
        )
    assert response.status_code == 200
    assert seen == [VENDOR_A_ID]


def test_rate_limited(api_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.routers.vendor_export.bump_rate_counter",
        lambda **_: (False, 45),
    )
    with patch(
        "app.routers.vendor_export.validate_export_date_range",
        wraps=lambda **kwargs: None,
    ):
        response = api_client.get(
            _export_url(),
            headers={"Authorization": f"Bearer {TOKEN_A}"},
        )
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"


def test_validate_export_date_range_unit() -> None:
    from app.errors import AppError
    from app.services.vendor_exports.orders_payouts_csv import validate_export_date_range

    validate_export_date_range(
        from_day=date(2026, 1, 1),
        to_day=date(2026, 1, 31),
        today_lusaka=date(2026, 12, 1),
    )
    with pytest.raises(AppError) as inverted:
        validate_export_date_range(
            from_day=date(2026, 2, 1),
            to_day=date(2026, 1, 1),
            today_lusaka=date(2026, 12, 1),
        )
    assert inverted.value.http_status == 400
    with pytest.raises(AppError) as future:
        validate_export_date_range(
            from_day=date(2026, 1, 1),
            to_day=date(2026, 2, 1),
            today_lusaka=date(2026, 1, 15),
        )
    assert future.value.http_status == 400


def test_csv_cell_neutralises_formula_prefixes() -> None:
    from app.services.vendor_exports.orders_payouts_csv import csv_cell

    assert csv_cell("=1+1") == "'=1+1"
    assert csv_cell("@cmd") == "'@cmd"
    assert csv_cell(-500) == "-500"


def test_ensure_export_row_cap() -> None:
    from app.errors import AppError
    from app.services.vendor_exports.orders_payouts_csv import (
        MAX_EXPORT_ROWS,
        ensure_export_row_cap,
    )

    ensure_export_row_cap(order_count=1, payout_count=1)
    with pytest.raises(AppError) as too_many:
        ensure_export_row_cap(
            order_count=MAX_EXPORT_ROWS,
            payout_count=1,
        )
    assert too_many.value.code == "export.too_many_rows"