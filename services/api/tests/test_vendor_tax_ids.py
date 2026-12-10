"""Vendor TPIN + per-order Smart Invoice no.: authz, validation, receipt fallback."""

from __future__ import annotations

import json
from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from app.services.db import SqlResult
from app.services.invoicing import issue
from app.services.invoicing.pdf import render_invoice_pdf
from fastapi.testclient import TestClient

USER_A = "11111111-1111-1111-1111-111111111111"
USER_B = "22222222-2222-2222-2222-222222222222"
VENDOR_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
VENDOR_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
BIZ_A = "a1a1a1a1-a1a1-a1a1-a1a1-a1a1a1a1a1a1"
BIZ_B = "b1b1b1b1-b1b1-b1b1-b1b1-b1b1b1b1b1b1"
ORDER_A = "0a0a0a0a-0a0a-0a0a-0a0a-0a0a0a0a0a0a"
ORDER_B = "0b0b0b0b-0b0b-0b0b-0b0b-0b0b0b0b0b0b"
ORDER_UNPAID = "0c0c0c0c-0c0c-0c0c-0c0c-0c0c0c0c0c0c"
GROUP = "99999999-9999-9999-9999-999999999999"
TOKEN = "vendor-token"


class FakeQuery:
    def __init__(self, table: FakeTable) -> None:
        self.table = table
        self.filters: list[tuple[str, Any]] = []
        self.single = False
        self.op: str | None = None
        self.payload: dict[str, Any] = {}
        self.columns = ""

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        _ = count
        self.columns = columns
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self.filters.append((column, value))
        return self

    def limit(self, _n: int) -> FakeQuery:
        return self

    def maybe_single(self) -> FakeQuery:
        self.single = True
        return self

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        self.op, self.payload = "update", payload
        return self

    def execute(self) -> MagicMock:
        if self.op == "update" and self.table.raise_on_update:
            raise self.table.raise_on_update
        touched = self.columns + " ".join(self.payload)
        if any(col in touched for col in self.table.missing_columns):
            raise RuntimeError("column does not exist")
        rows = [r for r in self.table.rows if all(r.get(c) == v for c, v in self.filters)]
        if self.op == "update":
            for row in rows:
                row.update(self.payload)
            return MagicMock(data=[dict(r) for r in rows])
        if self.single:
            return MagicMock(data=rows[0] if rows else None)
        return MagicMock(data=rows)


class FakeTable:
    def __init__(self, rows: list[dict[str, Any]] | None = None) -> None:
        self.rows = rows or []
        self.missing_columns: tuple[str, ...] = ()
        self.raise_on_update: Exception | None = None

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        return FakeQuery(self).select(columns, count=count)

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self).update(payload)


class FakeClient:
    def __init__(self) -> None:
        self.tables = {
            "vendors": FakeTable(
                [
                    {"id": VENDOR_A, "owner_user_id": USER_A, "business_id": BIZ_A},
                    {"id": VENDOR_B, "owner_user_id": USER_B, "business_id": BIZ_B},
                ]
            ),
            "vendor_businesses": FakeTable(
                [
                    {"id": BIZ_A, "owner_user_id": USER_A, "tpin": None, "tpin_verified_at": "x"},
                    {"id": BIZ_B, "owner_user_id": USER_B, "tpin": "2222222222"},
                ]
            ),
            "orders": FakeTable(
                [
                    {
                        "id": ORDER_A,
                        "vendor_id": VENDOR_A,
                        "checkout_group_id": GROUP,
                        "customer_id": USER_B,
                        "status": "placed",
                        "fulfilment": "pickup",
                        "cod": False,
                        "delivery_fee_ngwee": 0,
                        "created_at": "t",
                    },
                    {
                        "id": ORDER_B,
                        "vendor_id": VENDOR_B,
                        "checkout_group_id": GROUP,
                        "customer_id": USER_A,
                        "status": "placed",
                        "fulfilment": "pickup",
                        "cod": False,
                        "delivery_fee_ngwee": 0,
                        "created_at": "t",
                    },
                    {
                        "id": ORDER_UNPAID,
                        "vendor_id": VENDOR_A,
                        "checkout_group_id": "none",
                        "customer_id": USER_B,
                        "status": "placed",
                        "fulfilment": "pickup",
                        "cod": False,
                        "delivery_fee_ngwee": 0,
                        "created_at": "t",
                    },
                ]
            ),
            "payments": FakeTable([{"id": "p1", "checkout_group_id": GROUP, "status": "success"}]),
        }

    def table(self, name: str) -> FakeTable:
        return self.tables[name]


@pytest.fixture
def fake() -> FakeClient:
    return FakeClient()


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, fake: FakeClient) -> Generator[TestClient, None, None]:
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": USER_A, "exp": 9_999_999_999},
    )
    monkeypatch.setattr("app.core.auth._load_user_roles", lambda uid, sc: frozenset({"vendor"}))
    monkeypatch.setattr(
        "app.core.ratelimit_policies.bump_rate_counter", lambda **kw: (True, 0), raising=False
    )
    wrapper = MagicMock()
    wrapper.client = fake
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: wrapper)
    monkeypatch.setattr("app.supabase_client.get_supabase_service_client", lambda: wrapper)
    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: wrapper
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
    app.dependency_overrides.clear()


def _h() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


def test_vendor_sets_own_tpin_and_clears_verification(client: TestClient, fake: FakeClient) -> None:
    r = client.put("/vendor/profile/tpin", headers=_h(), json={"tpin": "1002 003 004"})
    assert r.status_code == 200, r.text
    assert r.json() == {"tpin": "1002003004", "tpin_verified_at": None}
    rows = {b["id"]: b for b in fake.tables["vendor_businesses"].rows}
    assert rows[BIZ_A]["tpin"] == "1002003004"
    assert rows[BIZ_A]["tpin_verified_at"] is None
    assert rows[BIZ_B]["tpin"] == "2222222222"  # other vendor untouched
    assert client.get("/vendor/profile/tpin", headers=_h()).json()["tpin"] == "1002003004"


@pytest.mark.parametrize("bad", ["12345", "12345678901", "abcdefghij", "100200300-"])
def test_bad_tpin_is_rejected(client: TestClient, fake: FakeClient, bad: str) -> None:
    r = client.put("/vendor/profile/tpin", headers=_h(), json={"tpin": bad})
    assert r.status_code in (400, 422)
    assert fake.tables["vendor_businesses"].rows[0]["tpin"] is None


def test_tpin_can_be_cleared(client: TestClient, fake: FakeClient) -> None:
    client.put("/vendor/profile/tpin", headers=_h(), json={"tpin": "1002003004"})
    r = client.put("/vendor/profile/tpin", headers=_h(), json={"tpin": ""})
    assert r.status_code == 200
    assert fake.tables["vendor_businesses"].rows[0]["tpin"] is None


def test_second_business_cannot_take_an_existing_tpin(client: TestClient, fake: FakeClient) -> None:
    # Business B already holds 2222222222; vendor A tries to register the same TPIN.
    r = client.put("/vendor/profile/tpin", headers=_h(), json={"tpin": "2222222222"})
    assert r.status_code == 409
    body = r.text
    assert "tpinTaken" in body
    # The 409 must not reveal who holds it.
    assert BIZ_B not in body and USER_B not in body and VENDOR_B not in body
    assert fake.tables["vendor_businesses"].rows[0]["tpin"] is None
    # The holder keeps it and can re-save it unchanged.
    assert fake.tables["vendor_businesses"].rows[1]["tpin"] == "2222222222"


def test_unique_index_race_is_also_a_409(
    client: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.routers.vendor_tax_ids.find_tpin_holder", lambda *a, **k: None)
    fake.tables["vendor_businesses"].raise_on_update = RuntimeError(
        'duplicate key value violates unique constraint "vendor_businesses_tpin_key" (23505)'
    )
    r = client.put("/vendor/profile/tpin", headers=_h(), json={"tpin": "2222222222"})
    assert r.status_code == 409
    assert "tpinTaken" in r.text


def test_non_owner_of_business_cannot_set_tpin(client: TestClient, fake: FakeClient) -> None:
    fake.tables["vendor_businesses"].rows[0]["owner_user_id"] = USER_B
    r = client.put("/vendor/profile/tpin", headers=_h(), json={"tpin": "1002003004"})
    assert r.status_code == 403
    assert fake.tables["vendor_businesses"].rows[0]["tpin"] is None


def test_vendor_sets_smart_invoice_no_on_own_paid_order(
    client: TestClient, fake: FakeClient
) -> None:
    r = client.put(
        f"/vendor/orders/{ORDER_A}/smart-invoice-no",
        headers=_h(),
        json={"seller_smart_invoice_no": "  SI-2026/0042 "},
    )
    assert r.status_code == 200, r.text
    assert r.json()["seller_smart_invoice_no"] == "SI-2026/0042"
    assert r.json()["seller_smart_invoice_no_set_at"]
    orders = {o["id"]: o for o in fake.tables["orders"].rows}
    assert orders[ORDER_A]["seller_smart_invoice_no"] == "SI-2026/0042"
    got = client.get(f"/vendor/orders/{ORDER_A}/smart-invoice-no", headers=_h())
    assert got.json()["seller_smart_invoice_no"] == "SI-2026/0042"


def test_vendor_cannot_touch_another_vendors_order(client: TestClient, fake: FakeClient) -> None:
    r = client.put(
        f"/vendor/orders/{ORDER_B}/smart-invoice-no",
        headers=_h(),
        json={"seller_smart_invoice_no": "SI-1"},
    )
    assert r.status_code == 403
    assert client.get(f"/vendor/orders/{ORDER_B}/smart-invoice-no", headers=_h()).status_code == 403
    orders = {o["id"]: o for o in fake.tables["orders"].rows}
    assert "seller_smart_invoice_no" not in orders[ORDER_B]


def test_unpaid_or_cancelled_order_is_refused(client: TestClient, fake: FakeClient) -> None:
    r = client.put(
        f"/vendor/orders/{ORDER_UNPAID}/smart-invoice-no",
        headers=_h(),
        json={"seller_smart_invoice_no": "SI-1"},
    )
    assert r.status_code == 409
    fake.tables["orders"].rows[0]["status"] = "cancelled"
    r = client.put(
        f"/vendor/orders/{ORDER_A}/smart-invoice-no",
        headers=_h(),
        json={"seller_smart_invoice_no": "SI-1"},
    )
    assert r.status_code == 409


@pytest.mark.parametrize("bad", ["x" * 65, "<script>", "-lead", "a;b"])
def test_bad_smart_invoice_no_is_rejected(client: TestClient, bad: str) -> None:
    r = client.put(
        f"/vendor/orders/{ORDER_A}/smart-invoice-no",
        headers=_h(),
        json={"seller_smart_invoice_no": bad},
    )
    assert r.status_code in (400, 422)


def test_missing_columns_answer_503_not_500(client: TestClient, fake: FakeClient) -> None:
    fake.tables["vendor_businesses"].missing_columns = ("tpin",)
    fake.tables["orders"].missing_columns = ("seller_smart_invoice_no",)
    assert client.get("/vendor/profile/tpin", headers=_h()).status_code == 503
    r = client.put("/vendor/profile/tpin", headers=_h(), json={"tpin": "1002003004"})
    assert r.status_code == 503
    r = client.put(
        f"/vendor/orders/{ORDER_A}/smart-invoice-no",
        headers=_h(),
        json={"seller_smart_invoice_no": "SI-1"},
    )
    assert r.status_code == 503


def test_receipt_meta_falls_back_when_columns_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def fake_sql(script: str) -> SqlResult:
        calls.append(script)
        if "seller_smart_invoice_no" in script:
            return SqlResult(False, [], 'column "seller_smart_invoice_no" does not exist')
        return SqlResult(
            True,
            [json.dumps({"order_ref": ORDER_A, "shop_name": "Shop", "cod": False})],
        )

    monkeypatch.setattr(issue, "run_sql_script", fake_sql)
    meta = issue.load_invoice_meta(ORDER_A)
    assert meta["seller"]["tpin"] is None
    assert meta["seller"]["smart_invoice_no"] is None

    def boom(_s: str) -> SqlResult:
        raise RuntimeError("db down")

    monkeypatch.setattr(issue, "run_sql_script", boom)
    assert issue.load_seller_tax_ids(ORDER_A) == (None, None)


def test_receipt_meta_carries_tpin_and_smart_no_and_pdf_prints_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_sql(script: str) -> SqlResult:
        if "seller_smart_invoice_no" in script:
            return SqlResult(True, [json.dumps({"tpin": "1002003004", "smart_invoice_no": "SI-7"})])
        return SqlResult(True, [json.dumps({"order_ref": ORDER_A, "shop_name": "Shop"})])

    monkeypatch.setattr(issue, "run_sql_script", fake_sql)
    meta = issue.load_invoice_meta(ORDER_A)
    assert meta["seller"]["tpin"] == "1002003004"
    assert meta["seller"]["smart_invoice_no"] == "SI-7"
    snapshot = {
        "series": "RCT-2026",
        "invoice_no": 1,
        "issued_at": "2026-12-10T08:00:00+00:00",
        "lines": [],
        "meta": meta,
    }
    pdf = render_invoice_pdf(snapshot)
    assert b"1002003004" in pdf and b"SI-7" in pdf
    assert rb"Seller TPIN \(as provided by seller\): 1002003004" in pdf
    meta["seller"].update(tpin=None, smart_invoice_no=None)
    plain = render_invoice_pdf(snapshot)
    assert b"TPIN not yet provided" in plain and b"Smart Invoice" not in plain
