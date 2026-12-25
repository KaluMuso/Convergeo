"""Private supplier invoice photo: only a full admin opens it, every open is recorded.

No live DB: a small fake service client stands in for Supabase.
"""

from __future__ import annotations

import re
from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.main import create_app
from fastapi.testclient import TestClient

VENDOR_USER = "22222222-2222-2222-2222-222222222222"
OTHER_VENDOR_USER = "44444444-4444-4444-4444-444444444444"
ADMIN_USER = "11111111-1111-1111-1111-111111111111"
STAFF_USER = "55555555-5555-5555-5555-555555555555"
VENDOR_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
OTHER_VENDOR_ID = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
INVOICE_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"
AUTH = {"Authorization": "Bearer valid.jwt.token"}
OWN_PATH = f"supplier-invoices/{VENDOR_ID}/invoice-{'a1' * 16}"


class FakeQuery:
    def __init__(self, table: FakeTable) -> None:
        self.table = table
        self.filters: list[tuple[str, Any]] = []
        self.op: str | None = None
        self.payload: dict[str, Any] = {}
        self.single = False

    def select(self, *_a: Any, **_k: Any) -> FakeQuery:
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self.filters.append((column, value))
        return self

    def order(self, *_a: Any, **_k: Any) -> FakeQuery:
        return self

    def limit(self, *_a: Any) -> FakeQuery:
        return self

    def maybe_single(self) -> FakeQuery:
        self.single = True
        return self

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        self.op, self.payload = "insert", payload
        return self

    def execute(self) -> MagicMock:
        if self.op == "insert":
            if any(
                r.get("storage_path") == self.payload.get("storage_path")
                for r in self.table.rows
                if "storage_path" in self.payload
            ):
                raise RuntimeError("duplicate key value violates unique constraint")
            row = {
                "id": INVOICE_ID,
                "created_at": "2026-12-25T10:00:00+00:00",
                "status": "received",
                **self.payload,
            }
            self.table.rows.append(row)
            return MagicMock(data=[dict(row)])
        rows = [dict(r) for r in self.table.rows if all(r.get(c) == v for c, v in self.filters)]
        return MagicMock(data=(rows[0] if rows else None) if self.single else rows)


class FakeTable:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def select(self, *a: Any, **k: Any) -> FakeQuery:
        return FakeQuery(self).select(*a, **k)

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self).insert(payload)


class FakeBucket:
    def __init__(self, owner: FakeClient) -> None:
        self.owner = owner

    def exists(self, path: str) -> bool:
        return path in self.owner.stored

    def create_signed_upload_url(self, path: str) -> dict[str, str]:
        self.owner.upload_paths.append(path)
        return {"signed_url": "https://storage.test/up", "token": "t"}

    def create_signed_url(self, path: str, ttl: int) -> dict[str, str]:
        self.owner.opened.append((path, ttl))
        return {"signedURL": "https://storage.test/view"}


class FakeClient:
    def __init__(self) -> None:
        self.tables = {
            name: FakeTable()
            for name in ("vendors", "vendor_supplier_invoices", "audit_log", "feature_flags")
        }
        self.upload_paths: list[str] = []
        self.opened: list[tuple[str, int]] = []
        self.stored: set[str] = {OWN_PATH}
        self.storage = MagicMock()
        self.storage.from_ = lambda _bucket: FakeBucket(self)

    def table(self, name: str) -> FakeTable:
        return self.tables[name]


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    f = FakeClient()
    wrapper = MagicMock()
    wrapper.client = f
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: wrapper)
    monkeypatch.setattr("app.core.admin_audit.get_supabase_service_client", lambda: wrapper)
    f.tables["vendors"].rows += [
        {"id": VENDOR_ID, "owner_user_id": VENDOR_USER},
        {"id": OTHER_VENDOR_ID, "owner_user_id": OTHER_VENDOR_USER},
    ]
    return f


def _flag(fake: FakeClient, on: bool) -> None:
    fake.tables["feature_flags"].rows = [{"flag": "supplier_invoice_upload", "enabled": on}]


def _as(monkeypatch: pytest.MonkeyPatch, user: str, roles: set[str]) -> None:
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": user, "exp": 9_999_999_999},
    )
    monkeypatch.setattr("app.core.auth._load_user_roles", lambda uid, sc: frozenset(roles))


def _stored(fake: FakeClient) -> None:
    fake.tables["vendor_supplier_invoices"].rows.append(
        {
            "id": INVOICE_ID,
            "vendor_id": VENDOR_ID,
            "storage_path": OWN_PATH,
            "brand_note": "Nike",
            "status": "received",
            "created_at": "2026-12-25T10:00:00+00:00",
        }
    )


def test_upload_is_off_until_the_flag_is_on(
    client: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as(monkeypatch, VENDOR_USER, {"vendor"})
    r = client.post("/vendor/supplier-invoices/sign", json={"file_size_bytes": 1000}, headers=AUTH)
    assert r.status_code == 403
    r = client.post("/vendor/supplier-invoices", json={"storage_path": OWN_PATH}, headers=AUTH)
    assert r.status_code == 403
    assert fake.upload_paths == []


def test_shop_signs_into_its_own_folder_only(
    client: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _flag(fake, True)
    _as(monkeypatch, VENDOR_USER, {"vendor"})
    r = client.post("/vendor/supplier-invoices/sign", json={"file_size_bytes": 1000}, headers=AUTH)
    assert r.status_code == 200
    assert re.fullmatch(
        rf"supplier-invoices/{VENDOR_ID}/invoice-[0-9a-f]{{32}}", fake.upload_paths[0]
    )
    too_big = client.post(
        "/vendor/supplier-invoices/sign", json={"file_size_bytes": 99_999_999}, headers=AUTH
    )
    assert too_big.status_code == 400


def test_shop_cannot_register_a_file_in_another_shops_folder(
    client: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _flag(fake, True)
    _as(monkeypatch, VENDOR_USER, {"vendor"})
    other_shops_file = f"supplier-invoices/{OTHER_VENDOR_ID}/invoice-{'b2' * 16}"
    fake.stored.add(other_shops_file)  # it really exists, but in another shop's folder
    for bad in (
        other_shops_file,
        f"kyc/{VENDOR_ID}/nrc-1",
        f"supplier-invoices/{VENDOR_ID}/../x",
    ):
        r = client.post("/vendor/supplier-invoices", json={"storage_path": bad}, headers=AUTH)
        assert r.status_code == 422, bad
        assert r.json()["error"]["code"] == "document_invalid", bad
    assert fake.tables["vendor_supplier_invoices"].rows == []


def test_shop_gets_a_receipt_with_no_path_or_link(
    client: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _flag(fake, True)
    _as(monkeypatch, VENDOR_USER, {"vendor"})
    r = client.post(
        "/vendor/supplier-invoices",
        json={"storage_path": OWN_PATH, "brand_note": " Nike "},
        headers=AUTH,
    )
    assert r.status_code == 201
    assert set(r.json()) == {"id", "status", "received_at"}
    assert r.json()["status"] == "received"
    assert fake.tables["vendor_supplier_invoices"].rows[0]["brand_note"] == "Nike"
    listed = client.get("/vendor/supplier-invoices", headers=AUTH).json()["items"]
    assert listed and set(listed[0]) == {"id", "status", "received_at"}
    assert OWN_PATH not in client.get("/vendor/supplier-invoices", headers=AUTH).text
    again = client.post("/vendor/supplier-invoices", json={"storage_path": OWN_PATH}, headers=AUTH)
    assert again.status_code == 409


def test_one_shop_never_sees_another_shops_invoices(
    client: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stored(fake)
    _as(monkeypatch, OTHER_VENDOR_USER, {"vendor"})
    assert client.get("/vendor/supplier-invoices", headers=AUTH).json()["items"] == []


def test_a_shop_cannot_open_the_picture(
    client: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stored(fake)
    _as(monkeypatch, VENDOR_USER, {"vendor"})
    r = client.post(f"/admin/supplier-invoices/{INVOICE_ID}/view", headers=AUTH)
    assert r.status_code in (401, 403)
    assert fake.opened == []


def test_delegated_staff_roles_cannot_open_it(
    client: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stored(fake)
    _as(monkeypatch, STAFF_USER, {"rbac_support"})
    # Even a delegated role that holds other admin permissions gets nothing here.
    monkeypatch.setattr(
        "app.core.auth.load_admin_permissions", lambda *_a, **_k: frozenset({"orders.read"})
    )
    r = client.post(f"/admin/supplier-invoices/{INVOICE_ID}/view", headers=AUTH)
    assert r.status_code == 403
    assert fake.opened == []
    assert fake.tables["audit_log"].rows == []


def test_staff_with_delegated_rights_cannot_open_it(
    client: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stored(fake)
    _as(monkeypatch, STAFF_USER, {"moderator"})
    r = client.post(f"/admin/supplier-invoices/{INVOICE_ID}/view", headers=AUTH)
    assert r.status_code == 403
    assert fake.opened == []
    assert fake.tables["audit_log"].rows == []


def test_full_admin_opens_it_and_the_open_is_recorded(
    client: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stored(fake)
    _as(monkeypatch, ADMIN_USER, {"admin"})
    r = client.post(f"/admin/supplier-invoices/{INVOICE_ID}/view", headers=AUTH)
    assert r.status_code == 200, r.text
    assert r.json() == {"signed_url": "https://storage.test/view", "expires_in_seconds": 300}
    assert fake.opened == [(OWN_PATH, 300)]
    audit = fake.tables["audit_log"].rows
    assert len(audit) == 1 and audit[0]["action"] == "admin.supplier_invoice.view"
    assert audit[0]["actor"] == ADMIN_USER and audit[0]["entity_id"] == INVOICE_ID
    assert OWN_PATH not in str(audit[0])
    assert r.headers["cache-control"] == "no-store"


def test_no_link_is_made_if_the_record_cannot_be_written(
    client: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stored(fake)
    _as(monkeypatch, ADMIN_USER, {"admin"})

    def boom(_payload: dict[str, Any]) -> Any:
        raise RuntimeError("audit down")

    monkeypatch.setattr(fake.tables["audit_log"], "insert", boom, raising=False)
    r = client.post(f"/admin/supplier-invoices/{INVOICE_ID}/view", headers=AUTH)
    assert r.status_code >= 500
    assert fake.opened == []


def test_unknown_invoice_is_404_and_not_recorded(
    client: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as(monkeypatch, ADMIN_USER, {"admin"})
    r = client.post(f"/admin/supplier-invoices/{INVOICE_ID}/view", headers=AUTH)
    assert r.status_code == 404
    assert fake.tables["audit_log"].rows == []


def test_admin_list_is_full_admin_only(
    client: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stored(fake)
    _as(monkeypatch, STAFF_USER, {"moderator"})
    assert (
        client.get(f"/admin/supplier-invoices?vendor_id={VENDOR_ID}", headers=AUTH).status_code
        == 403
    )
    _as(monkeypatch, ADMIN_USER, {"admin"})
    r = client.get(f"/admin/supplier-invoices?vendor_id={VENDOR_ID}", headers=AUTH)
    assert r.status_code == 200 and r.json()["items"][0]["brand_note"] == "Nike"
    assert OWN_PATH not in r.text


def test_guests_get_401(client: TestClient) -> None:
    assert client.get("/vendor/supplier-invoices").status_code == 401
    assert client.post(f"/admin/supplier-invoices/{INVOICE_ID}/view").status_code == 401


def test_a_path_with_no_file_behind_it_is_refused(
    client: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _flag(fake, True)
    _as(monkeypatch, VENDOR_USER, {"vendor"})
    fake.stored.clear()
    r = client.post("/vendor/supplier-invoices", json={"storage_path": OWN_PATH}, headers=AUTH)
    assert r.status_code == 422
    assert fake.tables["vendor_supplier_invoices"].rows == []


def test_a_bad_stored_path_is_never_opened_or_recorded(
    client: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stored(fake)
    fake.tables["vendor_supplier_invoices"].rows[0]["storage_path"] = f"kyc/{VENDOR_ID}/nrc-1"
    _as(monkeypatch, ADMIN_USER, {"admin"})
    r = client.post(f"/admin/supplier-invoices/{INVOICE_ID}/view", headers=AUTH)
    assert r.status_code == 422
    assert fake.opened == []
    assert fake.tables["audit_log"].rows == []
