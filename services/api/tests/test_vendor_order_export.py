"""Vendor order CSV export (#1333): format, formula safety, scoping, limits."""

from __future__ import annotations

import csv
import io
from collections.abc import Generator
from datetime import datetime
from decimal import Decimal
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from app.services.orders.export_csv import (
    HEADER,
    UTF8_BOM,
    build_rows,
    ngwee_to_zmw,
    render_csv,
    safe_text,
)
from fastapi.testclient import TestClient

USER_ID = "11111111-1111-1111-1111-111111111111"
VENDOR_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
OTHER_VENDOR_ID = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
ORDER_1 = "d0000000-0000-0000-0000-000000000001"
ORDER_2 = "d0000000-0000-0000-0000-000000000002"
ORDER_OTHER = "d0000000-0000-0000-0000-000000000009"
AUTH = {"Authorization": "Bearer t"}


class Q:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.f: list[tuple[str, str, Any]] = []
        self.sort: list[str] = []
        self.span: tuple[int, int] | None = None

    def select(self, *_a: Any, **_k: Any) -> Q:
        return self

    def eq(self, c: str, v: Any) -> Q:
        self.f.append(("eq", c, v))
        return self

    def in_(self, c: str, v: list[Any]) -> Q:
        self.f.append(("in", c, {str(x) for x in v}))
        return self

    def gte(self, c: str, v: Any) -> Q:
        self.f.append(("gte", c, datetime.fromisoformat(str(v))))
        return self

    def lt(self, c: str, v: Any) -> Q:
        self.f.append(("lt", c, datetime.fromisoformat(str(v))))
        return self

    def order(self, c: str, *, desc: bool = False) -> Q:
        self.sort.append(c)
        return self

    def range(self, a: int, b: int) -> Q:
        self.span = (a, b)
        return self

    def limit(self, _n: int) -> Q:
        return self

    def execute(self) -> Any:
        rows = list(self.rows)
        for op, c, v in self.f:
            if op == "eq":
                rows = [r for r in rows if r.get(c) == v]
            elif op == "in":
                rows = [r for r in rows if str(r.get(c)) in v]
            elif op == "gte":
                rows = [r for r in rows if datetime.fromisoformat(r[c]) >= v]
            else:
                rows = [r for r in rows if datetime.fromisoformat(r[c]) < v]
        for c in reversed(self.sort):
            rows.sort(key=lambda r: str(r.get(c, "")))
        if self.span is not None:
            rows = rows[self.span[0] : self.span[1] + 1]
        rows = rows[:1000]  # PostgREST answers at most 1000 rows, with no error
        return MagicMock(data=rows, count=len(rows))


class Fake:
    def __init__(self) -> None:
        self.t: dict[str, list[dict[str, Any]]] = {
            "vendors": [{"id": VENDOR_ID, "owner_user_id": USER_ID, "status": "active"}],
            "orders": [
                {
                    "id": ORDER_1,
                    "vendor_id": VENDOR_ID,
                    "status": "completed",
                    "fulfilment": "delivery",
                    "delivery_fee_ngwee": 1500,
                    "coupon_discount_ngwee": 500,
                    "checkout_group_id": "cg1",
                    "created_at": "2026-12-10T10:00:00+00:00",
                    "cod": False,
                },
                # 22:30 UTC on 11 Dec is 00:30 on 12 Dec in Lusaka.
                {
                    "id": ORDER_2,
                    "vendor_id": VENDOR_ID,
                    "status": "cancelled",
                    "fulfilment": "pickup",
                    "delivery_fee_ngwee": 0,
                    "created_at": "2026-12-11T22:30:00+00:00",
                    "cod": True,
                },
                {
                    "id": ORDER_OTHER,
                    "vendor_id": OTHER_VENDOR_ID,
                    "status": "completed",
                    "fulfilment": "pickup",
                    "delivery_fee_ngwee": 0,
                    "created_at": "2026-12-10T10:00:00+00:00",
                    "cod": False,
                },
            ],
            "payments": [{"checkout_group_id": "cg1", "status": "success"}],
            "order_items": [
                {
                    "id": "i1",
                    "order_id": ORDER_1,
                    "qty": 2,
                    "unit_price_ngwee": 12_345,
                    "title_snapshot": '=HYPERLINK("http://x","a"),b',
                },
                {
                    "id": "i2",
                    "order_id": ORDER_2,
                    "qty": 1,
                    "unit_price_ngwee": 5_000,
                    "title_snapshot": 'Tea, "loose" – Zambézi',
                },
                {
                    "id": "i9",
                    "order_id": ORDER_OTHER,
                    "qty": 1,
                    "unit_price_ngwee": 1,
                    "title_snapshot": "Not mine",
                },
            ],
        }

    def table(self, name: str) -> Q:
        return Q(self.t[name])


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "k")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "k")
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt", lambda t, s: {"sub": USER_ID, "exp": 9_999_999_999}
    )
    monkeypatch.setattr("app.core.auth._load_user_roles", lambda u, c: frozenset({"vendor"}))
    monkeypatch.setattr("app.routers.vendor_order_export.bump_rate_counter", lambda **_k: (True, 0))
    wrapper = MagicMock()
    wrapper.client = Fake()
    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: wrapper
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _parse(resp: Any) -> list[dict[str, str]]:
    text = resp.content.decode("utf-8")
    assert text.startswith(UTF8_BOM)
    return list(csv.DictReader(io.StringIO(text[1:])))


def test_formula_prefixes_are_made_literal() -> None:
    for bad in ("=1+1", "+1", "-1", "@SUM(A1)", "\t=1+1", "\r=1+1", "\n=1+1"):
        assert safe_text(bad) == "'" + bad.strip()
    assert safe_text("Phone case") == "Phone case"
    assert safe_text(None) == ""


def test_money_is_exact_decimal_with_a_dot() -> None:
    assert ngwee_to_zmw(123456) == "1234.56"
    assert ngwee_to_zmw(5) == "0.05"
    assert ngwee_to_zmw(0) == "0.00"
    assert ngwee_to_zmw(10**15 + 1) == "10000000000000.01"


def test_rows_sum_to_order_total_including_delivery() -> None:
    order = {
        "id": ORDER_1,
        "status": "completed",
        "fulfilment": "delivery",
        "delivery_fee_ngwee": 1500,
        "created_at": "2026-12-10T10:00:00Z",
        "cod": False,
    }
    rows = build_rows(
        [order], {ORDER_1: [{"id": "a", "qty": 3, "unit_price_ngwee": 999, "title_snapshot": "X"}]}
    )
    assert [r[HEADER.index("line_type")] for r in rows] == ["item", "delivery"]
    assert sum(int(r[HEADER.index("line_total_ngwee")]) for r in rows) == 3 * 999 + 1500
    assert sum(Decimal(r[HEADER.index("line_total_zmw")]) for r in rows) == Decimal("44.97")


def test_header_is_stable_and_has_no_payout_columns() -> None:
    assert render_csv([]).splitlines()[0].lstrip(UTF8_BOM).split(",") == list(HEADER)
    assert not any("payout" in h or "commission" in h or "fee_" in h for h in HEADER)


def test_export_requires_a_signed_in_vendor() -> None:
    with TestClient(create_app()) as c:
        assert c.get("/vendor/orders/export.csv").status_code in (401, 403)


def test_export_downloads_only_this_shops_orders_with_safe_cells(client: TestClient) -> None:
    resp = client.get(
        "/vendor/orders/export.csv",
        params={"from": "2026-12-01", "to": "2026-12-31"},
        headers=AUTH,
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    assert "attachment" in resp.headers["content-disposition"]
    assert resp.headers["cache-control"] == "private, no-store"
    assert b"\r\n" in resp.content
    rows = _parse(resp)
    assert {r["order_id"] for r in rows} == {ORDER_1, ORDER_2}
    assert "Not mine" not in resp.text
    hostile = next(r for r in rows if r["line_id"] == "i1")
    assert hostile["description"].startswith("'=HYPERLINK")
    assert hostile["line_total_zmw"] == "246.90"
    assert hostile["order_date"] == "2026-12-10"
    tea = next(r for r in rows if r["line_id"] == "i2")
    assert tea["description"] == 'Tea, "loose" – Zambézi'
    assert tea["payment_method"] == "cash_on_delivery"
    assert tea["order_date"] == "2026-12-12"  # Lusaka local day, not UTC


def test_date_window_uses_lusaka_days(client: TestClient) -> None:
    resp = client.get(
        "/vendor/orders/export.csv",
        params={"from": "2026-12-12", "to": "2026-12-12"},
        headers=AUTH,
    )
    assert {r["order_id"] for r in _parse(resp)} == {ORDER_2}


def test_status_filter(client: TestClient) -> None:
    resp = client.get(
        "/vendor/orders/export.csv",
        params={"from": "2026-12-01", "to": "2026-12-31", "status": "cancelled"},
        headers=AUTH,
    )
    assert {r["order_id"] for r in _parse(resp)} == {ORDER_2}
    bad = client.get("/vendor/orders/export.csv", params={"status": "paid; DROP"}, headers=AUTH)
    assert bad.status_code == 422


@pytest.mark.parametrize(
    "params",
    [
        {"from": "2026-12-31", "to": "2026-12-01"},
        {"from": "2020-01-01", "to": "2026-12-31"},
        {"from": "not-a-date"},
    ],
)
def test_bad_ranges_are_refused(client: TestClient, params: dict[str, str]) -> None:
    resp = client.get("/vendor/orders/export.csv", params=params, headers=AUTH)
    assert resp.status_code in (400, 422)


def test_export_is_rate_limited(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.routers.vendor_order_export.bump_rate_counter", lambda **_k: (False, 30)
    )
    resp = client.get("/vendor/orders/export.csv", headers=AUTH)
    assert resp.status_code == 429


def test_every_line_survives_the_thousand_row_response_cap(client: TestClient) -> None:
    fake: Fake = cast(Any, client.app).dependency_overrides[get_supabase_client]().client
    for n in range(100):
        oid = f"c0000000-0000-0000-0000-{n:012d}"
        fake.t["orders"].append(
            {
                "id": oid,
                "vendor_id": VENDOR_ID,
                "status": "completed",
                "fulfilment": "pickup",
                "delivery_fee_ngwee": 0,
                "created_at": "2026-12-15T10:00:00+00:00",
                "cod": True,
            }
        )
        for k in range(15):
            fake.t["order_items"].append(
                {
                    "id": f"i-{n:03d}-{k:02d}",
                    "order_id": oid,
                    "qty": 1,
                    "unit_price_ngwee": 100,
                    "title_snapshot": f"Item {k}",
                }
            )
    resp = client.get(
        "/vendor/orders/export.csv",
        params={"from": "2026-12-15", "to": "2026-12-15"},
        headers=AUTH,
    )
    rows = _parse(resp)
    assert len(rows) == 1500
    assert len({r["order_id"] for r in rows}) == 100


def test_coupon_is_a_negative_line_so_lines_add_up_to_what_was_charged(
    client: TestClient,
) -> None:
    rows = _parse(
        client.get(
            "/vendor/orders/export.csv",
            params={"from": "2026-12-10", "to": "2026-12-10"},
            headers=AUTH,
        )
    )
    mine = [r for r in rows if r["order_id"] == ORDER_1]
    assert [r["line_type"] for r in mine] == ["item", "delivery", "discount"]
    assert sum(int(r["line_total_ngwee"]) for r in mine) == 2 * 12_345 + 1500 - 500
    assert mine[-1]["line_total_zmw"] == "-5.00"


def test_no_money_received_column_that_could_mislead_an_accountant(client: TestClient) -> None:
    assert "payment_received" not in HEADER
    rows = _parse(
        client.get(
            "/vendor/orders/export.csv",
            params={"from": "2026-12-01", "to": "2026-12-31"},
            headers=AUTH,
        )
    )
    by_order = {r["order_id"]: r for r in rows}
    assert by_order[ORDER_1]["payment_method"] == "online"
    assert by_order[ORDER_2]["payment_method"] == "cash_on_delivery"
    assert by_order[ORDER_2]["status"] == "cancelled"


def test_semicolon_and_line_break_tricks_stay_text() -> None:
    assert safe_text("Tea;=1+1") == "Tea;'=1+1"
    assert safe_text("Tea;@SUM(A1)") == "Tea;'@SUM(A1)"
    assert safe_text('Tea;"=1+1;x') == "Tea;'\"=1+1;x"
    assert safe_text("Tea; =1+1") == "Tea;'  =1+1".replace("'  ", "' ")
    assert safe_text("line one\n=2+2") == "line one =2+2"
    assert safe_text("\n=2+2") == "'=2+2"


def test_ticket_and_service_orders_stay_out_of_the_accounts_file(client: TestClient) -> None:
    fake = cast(Any, client.app).dependency_overrides[get_supabase_client]().client
    base = {
        "vendor_id": VENDOR_ID,
        "status": "completed",
        "fulfilment": "pickup",
        "delivery_fee_ngwee": 0,
        "created_at": "2026-12-10T10:00:00+00:00",
        "cod": False,
    }
    fake.t["orders"] += [
        {**base, "id": "d0000000-0000-0000-0000-0000000000a1", "order_lane": "ticket"},
        {**base, "id": "d0000000-0000-0000-0000-0000000000a2"},  # direct ticket: goods lane
        {**base, "id": "d0000000-0000-0000-0000-0000000000a3"},  # service deposit
    ]
    for n, kind in (("a1", "ticket"), ("a2", "ticket"), ("a3", "service_deposit")):
        fake.t["order_items"].append(
            {
                "id": f"x{n}",
                "order_id": f"d0000000-0000-0000-0000-0000000000{n}",
                "qty": 1,
                "unit_price_ngwee": 100,
                "title_snapshot": f"{kind} line",
                "item_kind": kind,
            }
        )
    resp = client.get(
        "/vendor/orders/export.csv",
        params={"from": "2026-12-01", "to": "2026-12-31"},
        headers=AUTH,
    )
    assert resp.status_code == 200
    assert {r["order_id"] for r in _parse(resp)} == {ORDER_1, ORDER_2}
    assert "ticket line" not in resp.text and "service_deposit line" not in resp.text


def test_export_does_not_wave_through_other_limiter_errors(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(**_k: Any) -> tuple[bool, int]:
        raise RuntimeError("connection refused")

    monkeypatch.setattr("app.routers.vendor_order_export.bump_rate_counter", boom)
    with pytest.raises(RuntimeError, match="connection refused"):
        client.get("/vendor/orders/export.csv", headers=AUTH)


def test_export_still_downloads_when_the_limiter_scope_is_not_registered_yet(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(**_k: Any) -> tuple[bool, int]:
        raise RuntimeError("invalid rate counter scope")

    monkeypatch.setattr("app.routers.vendor_order_export.bump_rate_counter", boom)
    resp = client.get("/vendor/orders/export.csv", headers=AUTH)
    assert resp.status_code == 200
