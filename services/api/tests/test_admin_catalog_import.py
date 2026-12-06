"""Admin catalog CSV import: validation, commit, undo, and authz failure paths."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.main import create_app
from app.services import catalog_import as svc
from fastapi.testclient import TestClient

ACTOR_ID = "11111111-1111-1111-1111-111111111111"
CAT_PHONES = "dddddddd-dddd-dddd-dddd-dddddddddddd"
CAT_BAD = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
TOKEN = {"Authorization": "Bearer valid.jwt.token"}

HEADER = (
    "name,brand,category_slug,description,spec_key_1,spec_value_1,aliases,source_vendor,"
    "vendor_confirmed\n"
)
GOOD = 'Samsung Galaxy A15 128GB,Samsung,mobile-phones,"6.5 in",storage,128GB,A15,Shop A,yes\n'


class FakeQuery:
    def __init__(self, table: FakeTable) -> None:
        self.table = table
        self.filters: list[tuple[str, str, Any]] = []
        self.op = "select"
        self.payload: Any = None
        self.window: tuple[int, int] | None = None

    def select(self, *_a: Any, **_k: Any) -> FakeQuery:
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self.filters.append(("eq", column, value))
        return self

    def in_(self, column: str, values: list[Any]) -> FakeQuery:
        self.filters.append(("in", column, list(values)))
        return self

    def order(self, *_a: Any, **_k: Any) -> FakeQuery:
        return self

    def range(self, start: int, end: int) -> FakeQuery:
        self.window = (start, end)
        return self

    def update(self, payload: Any) -> FakeQuery:
        self.op, self.payload = "update", payload
        return self

    def insert(self, payload: Any) -> FakeQuery:
        self.op, self.payload = "insert", payload
        return self

    def delete(self) -> FakeQuery:
        self.op = "delete"
        return self

    def _match(self, row: dict[str, Any]) -> bool:
        for kind, column, value in self.filters:
            if kind == "eq" and row.get(column) != value:
                return False
            if kind == "in" and row.get(column) not in value:
                return False
        return True

    def execute(self) -> MagicMock:
        rows = self.table.rows
        if self.op == "insert":
            if self.table.fail_insert:
                return MagicMock(data=[])
            items = self.payload if isinstance(self.payload, list) else [self.payload]
            added = [
                {**item, "id": item.get("id", f"id-{len(rows) + i}")}
                for i, item in enumerate(items)
            ]
            rows.extend(added)
            return MagicMock(data=added)
        if self.op == "delete":
            gone = [r for r in rows if self._match(r)]
            rows[:] = [r for r in rows if not self._match(r)]
            return MagicMock(data=gone)
        if self.op == "update":
            hit = [r for r in rows if self._match(r)]
            for r in hit:
                r.update(self.payload)
            return MagicMock(data=[dict(r) for r in hit])
        found = [dict(r) for r in rows if self._match(r)]
        if self.window is not None:
            found = found[self.window[0] : self.window[1] + 1]
        return MagicMock(data=found)


class FakeTable:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []
        self.fail_insert = False

    def __getattr__(self, name: str) -> Any:
        return getattr(FakeQuery(self), name)


class FakeClient:
    def __init__(self) -> None:
        self.tables = {
            n: FakeTable()
            for n in (
                "categories",
                "products",
                "vendor_listings",
                "order_item_products",
                "audit_log",
            )
        }
        self.tables["categories"].rows += [
            {"id": CAT_PHONES, "slug": "mobile-phones", "prohibited": False},
            {"id": CAT_BAD, "slug": "alcohol", "prohibited": True},
        ]

    def table(self, name: str) -> FakeTable:
        return self.tables[name]


@pytest.fixture
def api() -> Generator[TestClient, None, None]:
    with TestClient(create_app(), raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def db(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    client = FakeClient()
    wrapper = MagicMock()
    wrapper.client = client
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: wrapper)
    monkeypatch.setattr("app.core.admin_audit.get_supabase_service_client", lambda: wrapper)
    monkeypatch.setattr("app.routers.admin_catalog_import.get_supabase_client", lambda: wrapper)
    return client


def _as(monkeypatch: pytest.MonkeyPatch, roles: frozenset[str]) -> None:
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": ACTOR_ID, "exp": 9_999_999_999},
    )
    monkeypatch.setattr("app.core.auth._load_user_roles", lambda uid, sc: roles)


def _post(api: TestClient, path: str, csv_text: str, **extra: Any) -> Any:
    return api.post(
        f"/admin/catalog-import/{path}", json={"csv_text": csv_text, **extra}, headers=TOKEN
    )


def _seed_existing(
    db: FakeClient, name: str = "Tecno Spark 10", slug: str = "tecno-spark-10"
) -> str:
    db.tables["products"].rows.append(
        {
            "id": "p-existing",
            "name": name,
            "slug": slug,
            "brand": "Tecno",
            "category_id": CAT_PHONES,
            "status": "active",
        }
    )
    return "p-existing"


def test_preview_valid_row_writes_no_products(
    api: TestClient, db: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as(monkeypatch, frozenset({"admin"}))
    res = _post(api, "preview", HEADER + GOOD)
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True and body["valid"] == 1
    assert body["rows"][0]["slug"] == "samsung-galaxy-a15-128gb"
    assert db.tables["products"].rows == []


def test_commit_inserts_active_products_with_audit_per_product_and_batch(
    api: TestClient, db: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as(monkeypatch, frozenset({"admin"}))
    second = "Itel A60 32GB,Itel,mobile-phones,,storage,32GB,,Shop A,yes\n"
    res = _post(api, "commit", HEADER + GOOD + second)
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["created"] == 2
    rows = db.tables["products"].rows
    assert {r["status"] for r in rows} == {"active"}
    assert all("price" not in " ".join(r) for r in rows)
    audit = db.tables["audit_log"].rows
    per_product = [a for a in audit if a["action"] == "admin.catalog_import.product_created"]
    batch = [a for a in audit if a["action"] == "admin.catalog_import.commit"]
    assert len(per_product) == 2 and len(batch) == 1
    assert {a["after"]["batch_id"] for a in per_product} == {out["batch_id"]}
    assert batch[0]["entity_id"] == out["batch_id"]


@pytest.mark.parametrize(
    "line,error",
    [
        ("Phone A,B,nope,,storage,1,,,yes\n", svc.E_CATEGORY_UNKNOWN),
        ("Phone A,B,alcohol,,storage,1,,,yes\n", svc.E_CATEGORY_PROHIBITED),
        ("Phone A,B,mobile-phones,,,,,,yes\n", svc.E_SPECS_REQUIRED),
        ("Phone A,B,mobile-phones,,storage,,,,yes\n", svc.E_SPEC_PAIR),
        ("Phone A,B,mobile-phones,,storage,1,,,no\n", svc.E_NOT_CONFIRMED),
        ("PHONE AAAA,B,mobile-phones,,storage,1,,,yes\n", svc.E_NAME),
        (",B,mobile-phones,,storage,1,,,yes\n", svc.E_NAME),
    ],
)
def test_row_errors_block_commit_and_write_nothing(
    api: TestClient,
    db: FakeClient,
    monkeypatch: pytest.MonkeyPatch,
    line: str,
    error: str,
) -> None:
    _as(monkeypatch, frozenset({"admin"}))
    preview = _post(api, "preview", HEADER + line).json()
    assert error in preview["rows"][0]["errors"]
    res = _post(api, "commit", HEADER + GOOD + line)
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "catalog_import_has_errors"
    assert db.tables["products"].rows == []


@pytest.mark.parametrize("column", ["price_ngwee", "price", "stock_qty", "image_url", "photo"])
def test_forbidden_columns_reject_whole_file(
    api: TestClient, db: FakeClient, monkeypatch: pytest.MonkeyPatch, column: str
) -> None:
    _as(monkeypatch, frozenset({"admin"}))
    csv_text = HEADER.strip() + f",{column}\n" + GOOD.strip() + ",1\n"
    res = _post(api, "preview", csv_text)
    assert res.status_code == 422
    assert res.json()["error"]["message"] == svc.E_FORBIDDEN_COLUMN


def test_unknown_and_missing_columns_and_limits(
    api: TestClient, db: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as(monkeypatch, frozenset({"admin"}))
    assert _post(api, "preview", "name,wat\nA,B\n").status_code == 422
    assert _post(api, "preview", "name,brand\nA,B\n").status_code == 422
    many = HEADER + GOOD * (svc.MAX_CSV_ROWS + 1)
    assert _post(api, "preview", many).status_code == 422


def test_exact_duplicate_of_existing_and_in_file_are_errors(
    api: TestClient, db: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as(monkeypatch, frozenset({"admin"}))
    _seed_existing(db)
    dup_existing = "Tecno Spark 10,Tecno,mobile-phones,,storage,64GB,,,yes\n"
    body = _post(api, "preview", HEADER + dup_existing + GOOD + GOOD).json()
    assert svc.E_DUPLICATE_EXISTING in body["rows"][0]["errors"]
    assert svc.E_DUPLICATE_IN_FILE in body["rows"][2]["errors"]
    assert body["ok"] is False


def test_near_duplicate_warns_and_needs_acknowledgement(
    api: TestClient, db: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as(monkeypatch, frozenset({"admin"}))
    _seed_existing(db, name="Samsung Galaxy A15 128 GB", slug="samsung-galaxy-a15-128-gb")
    preview = _post(api, "preview", HEADER + GOOD).json()
    assert preview["near_duplicates"] == 1
    assert preview["rows"][0]["warnings"][0]["code"] == svc.W_NEAR_DUPLICATE
    blocked = _post(api, "commit", HEADER + GOOD)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "catalog_import_near_duplicates"
    ok = _post(api, "commit", HEADER + GOOD, acknowledge_near_duplicates=True)
    assert ok.status_code == 200


def test_slug_collision_gets_suffix(
    api: TestClient, db: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as(monkeypatch, frozenset({"admin"}))
    _seed_existing(db, name="Other", slug="samsung-galaxy-a15-128gb")
    body = _post(api, "preview", HEADER + GOOD).json()
    assert body["rows"][0]["slug"] == "samsung-galaxy-a15-128gb-2"


def test_insert_failure_leaves_nothing(
    api: TestClient, db: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as(monkeypatch, frozenset({"admin"}))
    db.tables["products"].fail_insert = True
    res = _post(api, "commit", HEADER + GOOD)
    assert res.status_code == 500
    assert db.tables["products"].rows == []


def test_audit_failure_rolls_back_products(
    api: TestClient, db: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as(monkeypatch, frozenset({"admin"}))
    db.tables["audit_log"].fail_insert = True
    res = _post(api, "commit", HEADER + GOOD)
    assert res.status_code >= 500
    assert db.tables["products"].rows == []


def _undo(api: TestClient, batch: str) -> Any:
    return api.post(f"/admin/catalog-import/batches/{batch}/undo", headers=TOKEN)


def _two_products(api: TestClient) -> dict[str, Any]:
    second = "Itel A60 32GB,Itel,mobile-phones,,storage,32GB,,,yes\n"
    return _post(api, "commit", HEADER + GOOD + second).json()  # type: ignore[no-any-return]


def test_undo_archives_instead_of_deleting_and_skips_products_in_use(
    api: TestClient, db: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as(monkeypatch, frozenset({"admin"}))
    out = _two_products(api)
    used = out["product_ids"][0]
    db.tables["vendor_listings"].rows.append({"id": "l1", "product_id": used})
    res = _undo(api, out["batch_id"])
    assert res.status_code == 200, res.text
    assert res.json()["archived"] == 1 and res.json()["skipped_in_use"] == [used]
    by_id = {r["id"]: r for r in db.tables["products"].rows}
    assert len(by_id) == 2, "undo must never delete rows (no FK cascade)"
    assert by_id[used]["status"] == "active"
    other = out["product_ids"][1]
    assert by_id[other]["status"] == "merged"
    assert _undo(api, out["batch_id"]).status_code == 409


def test_undo_skips_edited_products_and_products_on_orders(
    api: TestClient, db: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as(monkeypatch, frozenset({"admin"}))
    out = _two_products(api)
    edited, ordered = out["product_ids"]
    for row in db.tables["products"].rows:
        if row["id"] == edited:
            row["updated_at"] = "2026-12-06T02:00:00Z"
    db.tables["order_item_products"].rows.append({"product_id": ordered})
    res = _undo(api, out["batch_id"])
    assert res.json()["archived"] == 0
    assert sorted(res.json()["skipped_in_use"]) == sorted(out["product_ids"])
    assert {r["status"] for r in db.tables["products"].rows} == {"active"}


def test_undo_ignores_ids_that_only_the_commit_row_claims(
    api: TestClient, db: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as(monkeypatch, frozenset({"admin"}))
    out = _two_products(api)
    victim = {
        "id": "someone-elses-product",
        "name": "Real product",
        "status": "active",
        "created_at": "t",
        "updated_at": "t",
    }
    db.tables["products"].rows.append(victim)
    for row in db.tables["audit_log"].rows:
        if row["action"] == "admin.catalog_import.commit":
            row["after"]["product_ids"].append("someone-elses-product")
    res = _undo(api, out["batch_id"])
    assert res.status_code == 200
    assert victim["status"] == "active"


def test_paging_sees_more_than_one_page_of_existing_products_including_merged(
    api: TestClient, db: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as(monkeypatch, frozenset({"admin"}))
    for i in range(1100):
        db.tables["products"].rows.append(
            {
                "id": f"p{i}",
                "name": f"Filler {i}",
                "slug": f"filler-{i}",
                "brand": None,
                "category_id": CAT_PHONES,
                "status": "merged" if i % 2 else "active",
            }
        )
    db.tables["products"].rows.append(
        {
            "id": "late",
            "name": "Samsung Galaxy A15 128GB",
            "slug": "x",
            "brand": "Samsung",
            "category_id": CAT_PHONES,
            "status": "merged",
        }
    )
    body = _post(api, "preview", HEADER + GOOD).json()
    assert svc.E_DUPLICATE_EXISTING in body["rows"][0]["errors"]


def test_malformed_csv_is_422_not_500(
    api: TestClient, db: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as(monkeypatch, frozenset({"admin"}))
    huge = HEADER + '"' + ("a" * 140_000) + '",B,mobile-phones,,storage,1,,,yes\n'
    assert _post(api, "preview", huge).status_code == 422
    assert (
        _post(api, "preview", HEADER + "A\x00B,B,mobile-phones,,storage,1,,,yes\n").status_code
        == 422
    )


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@"])
def test_formula_prefixed_cells_are_rejected(
    api: TestClient, db: FakeClient, monkeypatch: pytest.MonkeyPatch, prefix: str
) -> None:
    _as(monkeypatch, frozenset({"admin"}))
    line = f'Itel A60,Itel,mobile-phones,"{prefix}cmd",storage,32GB,,,yes\n'
    body = _post(api, "preview", HEADER + line).json()
    assert svc.E_FORMULA in body["rows"][0]["errors"]


def test_length_caps(api: TestClient, db: FakeClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _as(monkeypatch, frozenset({"admin"}))
    line = f"Itel A60,{'B' * 81},mobile-phones,{'d' * 1001},storage,{'v' * 121},,,yes\n"
    body = _post(api, "preview", HEADER + line).json()
    assert svc.E_TOO_LONG in body["rows"][0]["errors"]


def test_undo_unknown_batch_404(
    api: TestClient, db: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as(monkeypatch, frozenset({"admin"}))
    res = api.post(
        "/admin/catalog-import/batches/99999999-9999-9999-9999-999999999999/undo", headers=TOKEN
    )
    assert res.status_code == 404


@pytest.mark.parametrize("roles", [frozenset({"moderator"}), frozenset({"vendor"}), frozenset()])
@pytest.mark.parametrize("path", ["preview", "commit"])
def test_non_admin_is_refused_and_nothing_written(
    api: TestClient,
    db: FakeClient,
    monkeypatch: pytest.MonkeyPatch,
    roles: frozenset[str],
    path: str,
) -> None:
    _as(monkeypatch, roles)
    res = _post(api, path, HEADER + GOOD)
    assert res.status_code == 403
    assert db.tables["products"].rows == []


def test_non_admin_cannot_undo(
    api: TestClient, db: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as(monkeypatch, frozenset({"moderator"}))
    res = api.post(
        "/admin/catalog-import/batches/99999999-9999-9999-9999-999999999999/undo", headers=TOKEN
    )
    assert res.status_code == 403


def test_unauthenticated_is_refused(api: TestClient, db: FakeClient) -> None:
    res = api.post("/admin/catalog-import/preview", json={"csv_text": HEADER + GOOD})
    assert res.status_code in {401, 403}
