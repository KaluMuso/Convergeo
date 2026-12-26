"""The admin list of shops and the WhatsApp number each one may use."""

from __future__ import annotations

import re
from collections.abc import Generator
from types import SimpleNamespace
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from tests.test_csv_import import _auth_headers
from tests.test_wa_safeguards import _client

SHOP, MOVED, NEW, CLOSED, WAITING = (str(UUID(int=n)) for n in range(1, 6))


class _Query:
    def __init__(self, found: list[dict[str, Any]], log: list[str]) -> None:
        self.found, self.log = found, log
        self.data: list[dict[str, Any]] = []

    def select(self, *_: Any) -> _Query:
        return self

    def order(self, *_: Any) -> _Query:
        return self

    def eq(self, column: str, value: Any) -> _Query:
        self.found = [row for row in self.found if row.get(column) == value]
        return self

    def neq(self, column: str, value: Any) -> _Query:
        self.found = [row for row in self.found if row.get(column) != value]
        return self

    def in_(self, column: str, values: list[str]) -> _Query:
        self.found = [row for row in self.found if row[column] in values]
        return self

    def is_(self, column: str, _null: str) -> _Query:
        self.found = [row for row in self.found if row.get(column) is None]
        return self

    def ilike(self, column: str, pattern: str) -> _Query:
        self.log.append(pattern)
        wanted = re.escape(pattern.strip("%")).replace("_", ".")
        self.found = [row for row in self.found if re.search(wanted, row[column], re.I)]
        return self

    def range(self, start: int, end: int) -> _Query:
        self.found = self.found[start : end + 1]
        return self

    def execute(self) -> SimpleNamespace:
        return SimpleNamespace(data=[dict(row) for row in self.found])


class _Db:
    def __init__(self) -> None:
        self.patterns: list[str] = []
        self.tables: dict[str, list[dict[str, Any]]] = {
            "vendors": [
                _vendor(SHOP, "Banda Hardware"),
                _vendor(MOVED, "Phiri Shoes"),
                _vendor(NEW, "Zulu Books"),
                _vendor(CLOSED, "100% Cotton", status="suspended"),
                _vendor(WAITING, "Not Checked Yet", status="pending_kyc"),
            ],
            "profiles": [
                {"id": f"owner-{SHOP}", "phone": "+260970000001"},
                {"id": f"owner-{MOVED}", "phone": "+260970000009"},
                {"id": f"owner-{NEW}", "phone": None},
                {"id": f"owner-{CLOSED}", "phone": "+260970000004"},
            ],
            "whatsapp_vendor_numbers": [
                _number(SHOP, "+260970000001"),
                _number(MOVED, "+260970000002"),
                _number(CLOSED, "+260970000004"),
                _number(NEW, "+260970000003", revoked_at="2026-12-20T10:00:00+00:00"),
            ],
        }

    def table(self, name: str) -> _Query:
        return _Query(list(self.tables.get(name, [])), self.patterns)


def _vendor(vendor_id: str, name: str, status: str = "active") -> dict[str, Any]:
    return {
        "id": vendor_id,
        "display_name": name,
        "owner_user_id": f"owner-{vendor_id}",
        "status": status,
        "kyc_tier": 1,
    }


def _number(vendor_id: str, phone: str, revoked_at: str | None = None) -> dict[str, Any]:
    return {
        "vendor_id": vendor_id,
        "phone": phone,
        "bound_at": "2026-12-22T10:00:00+00:00",
        "revoked_at": revoked_at,
    }


@pytest.fixture
def db() -> _Db:
    return _Db()


@pytest.fixture
def admin(monkeypatch: pytest.MonkeyPatch, db: _Db) -> Generator[TestClient, None, None]:
    yield from _client(monkeypatch, db, frozenset({"admin"}))  # type: ignore[arg-type]


def _shops(client: TestClient, query: str = "") -> dict[str, Any]:
    response = client.get(f"/admin/whatsapp-shops{query}", headers=_auth_headers())
    assert response.status_code == 200, response.text
    found: dict[str, Any] = response.json()
    return found


def test_shops_show_the_last_digits_and_whether_the_number_still_works(
    admin: TestClient,
) -> None:
    body = _shops(admin)
    seen = [
        (shop["name"], shop["owner_phone_last4"], shop["phone_last4"], shop["matches_owner"])
        for shop in body["shops"]
    ]
    assert seen == [
        ("Banda Hardware", "0001", "0001", True),
        ("Phiri Shoes", "0009", "0002", False),
        ("Zulu Books", None, None, False),
        ("100% Cotton", "0004", "0004", True),
    ]
    # A closed shop stays on the list: its number may be needed for another shop.
    assert [shop["open"] for shop in body["shops"]] == [True, True, True, False]
    assert body["more"] is False
    assert "+260" not in str(body)


def test_the_search_finds_names_with_special_characters(admin: TestClient, db: _Db) -> None:
    assert [shop["name"] for shop in _shops(admin, "?q=phiri%20")["shops"]] == ["Phiri Shoes"]
    assert [shop["name"] for shop in _shops(admin, "?q=100%25%20c")["shops"]] == ["100% Cotton"]
    assert db.patterns == ["%phiri%", "%100_ c%"]


def test_a_long_list_comes_in_pages(admin: TestClient, db: _Db) -> None:
    db.tables["vendors"] = [_vendor(str(UUID(int=n)), f"Shop {n:03}") for n in range(1, 62)]
    first, second = _shops(admin), _shops(admin, "?page=2")
    assert (len(first["shops"]), first["more"]) == (50, True)
    assert (len(second["shops"]), second["more"]) == (11, False)


@pytest.mark.parametrize("role", ["moderator", "vendor", "customer"])
def test_nobody_but_a_full_admin_sees_the_list(
    monkeypatch: pytest.MonkeyPatch, db: _Db, role: str
) -> None:
    for client in _client(monkeypatch, db, frozenset({role})):  # type: ignore[arg-type]
        assert client.get("/admin/whatsapp-shops", headers=_auth_headers()).status_code == 403
