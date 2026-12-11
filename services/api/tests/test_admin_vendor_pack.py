from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pytest
from app.main import create_app
from fastapi.testclient import TestClient
from tests.test_csv_import import (
    VENDOR_ID,
    FakeSupabaseClient,
    FakeTable,
    _apply_supabase_overrides,
    _auth_headers,
    _mock_auth,
    _mock_supabase,
    _seed_base,
    _valid_row,
)

APPLY = f"/admin/vendors/{VENDOR_ID}/listing-pack"
PREVIEW = APPLY + "/preview"


@pytest.fixture
def fake() -> FakeSupabaseClient:
    from app.services.kyc.caps import clear_vendor_cap_cache

    clear_vendor_cap_cache()
    client = FakeSupabaseClient()
    client.tables["listing_images"] = FakeTable()
    client.tables["audit_log"] = FakeTable()
    return client


def _client(
    monkeypatch: pytest.MonkeyPatch, fake: FakeSupabaseClient, roles: frozenset[str]
) -> Generator[TestClient, None, None]:
    _mock_auth(monkeypatch)
    monkeypatch.setattr("app.core.auth._load_user_roles", lambda user_id, service_client: roles)
    wrapper = _mock_supabase(monkeypatch, fake)
    monkeypatch.setattr("app.core.admin_audit.get_supabase_service_client", lambda: wrapper)
    _seed_base(fake)
    app = create_app()
    _apply_supabase_overrides(app, wrapper)
    with TestClient(app, raise_server_exceptions=False) as tc:
        yield tc
    app.dependency_overrides.clear()


@pytest.fixture
def admin_client(
    monkeypatch: pytest.MonkeyPatch, fake: FakeSupabaseClient
) -> Generator[TestClient, None, None]:
    yield from _client(monkeypatch, fake, frozenset({"admin"}))


@pytest.fixture
def vendor_only_client(
    monkeypatch: pytest.MonkeyPatch, fake: FakeSupabaseClient
) -> Generator[TestClient, None, None]:
    yield from _client(monkeypatch, fake, frozenset({"vendor"}))


@pytest.fixture
def moderator_client(
    monkeypatch: pytest.MonkeyPatch, fake: FakeSupabaseClient
) -> Generator[TestClient, None, None]:
    yield from _client(monkeypatch, fake, frozenset({"moderator"}))


def _rows(sku: str = "SKU-1", **extra: str) -> list[dict[str, str]]:
    return [{**_valid_row(sku), "status": "active", **extra}]


def _post(c: TestClient, url: str, rows: list[dict[str, str]]) -> Any:
    return c.post(url, headers=_auth_headers(), json={"rows": rows})


# --- access ---------------------------------------------------------------


@pytest.mark.parametrize("url", [APPLY, PREVIEW])
def test_vendor_role_refused(vendor_only_client: TestClient, url: str) -> None:
    assert _post(vendor_only_client, url, _rows()).status_code in (401, 403)


@pytest.mark.parametrize("url", [APPLY, PREVIEW])
def test_moderator_refused(moderator_client: TestClient, url: str) -> None:
    assert _post(moderator_client, url, _rows()).status_code in (401, 403)


@pytest.mark.parametrize("url", [APPLY, PREVIEW])
def test_anonymous_refused(admin_client: TestClient, url: str) -> None:
    r = admin_client.post(url, json={"rows": _rows()})
    assert r.status_code in (401, 403)


# --- preview writes nothing ------------------------------------------------


def test_preview_writes_nothing(admin_client: TestClient, fake: FakeSupabaseClient) -> None:
    r = _post(admin_client, PREVIEW, _rows(photo_public_ids="shops/a1"))
    assert r.status_code == 200, r.text
    assert r.json()["applied"] is False
    assert fake.tables["vendor_listings"].rows == []
    assert fake.tables["listing_images"].rows == []
    assert fake.tables["audit_log"].rows == []


# --- apply: drafts, audit ---------------------------------------------------


def test_apply_forces_draft_and_writes_audit_row(
    admin_client: TestClient, fake: FakeSupabaseClient
) -> None:
    r = _post(admin_client, APPLY, _rows())
    assert r.status_code == 200, r.text
    assert r.json()["ok"] == 1
    assert [x["status"] for x in fake.tables["vendor_listings"].rows] == ["draft"]
    audit = fake.tables["audit_log"].rows
    assert len(audit) == 1
    assert audit[0]["action"] == "vendor_listing_pack.apply"
    assert audit[0]["entity_id"] == VENDOR_ID
    assert audit[0]["after"]["skus_ok"] == ["SKU-1"]


def test_vendor_id_in_file_is_ignored(admin_client: TestClient, fake: FakeSupabaseClient) -> None:
    other = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    r = _post(admin_client, APPLY, _rows(vendor_id=other))
    assert r.status_code == 200, r.text
    assert {x["vendor_id"] for x in fake.tables["vendor_listings"].rows} == {VENDOR_ID}


# --- existing live SKU must never be touched --------------------------------


def _seed_listing(fake: FakeSupabaseClient, status: str) -> dict[str, Any]:
    row = {
        "id": "listing-live",
        "vendor_id": VENDOR_ID,
        "sku": "SKU-1",
        "title_override": "Live item",
        "product_id": "90000000-0000-0000-0000-000000000001",
        "price_ngwee": 9900,
        "status": status,
    }
    fake.tables["vendor_listings"].rows.append(row)
    return row


@pytest.mark.parametrize("status", ["active", "paused"])
def test_existing_non_draft_sku_rejected_in_preview_and_apply(
    admin_client: TestClient, fake: FakeSupabaseClient, status: str
) -> None:
    live = _seed_listing(fake, status)
    before = dict(live)
    for url in (PREVIEW, APPLY):
        r = _post(admin_client, url, _rows())
        assert r.status_code == 200, r.text
        row = r.json()["rows"][0]
        assert row["ok"] is False
        assert any("already exists" in e for e in row["errors"])
    assert fake.tables["vendor_listings"].rows == [before]  # untouched


def test_existing_draft_sku_is_updated_and_stays_draft(
    admin_client: TestClient, fake: FakeSupabaseClient
) -> None:
    assert _post(admin_client, APPLY, _rows()).json()["ok"] == 1
    r = _post(admin_client, APPLY, _rows(price_ngwee="12345"))
    assert r.status_code == 200, r.text
    assert r.json()["rows"][0]["ok"] is True, r.json()["rows"][0]
    rows = fake.tables["vendor_listings"].rows
    assert len(rows) == 1
    assert rows[0]["status"] == "draft"
    assert rows[0]["price_ngwee"] == 12345


# --- vendor eligibility (allowlist) ----------------------------------------


@pytest.mark.parametrize("status", ["suspended", "draft", "suspended_compliance"])
def test_ineligible_vendor_refused_and_untouched(
    admin_client: TestClient, fake: FakeSupabaseClient, status: str
) -> None:
    fake.tables["vendors"].rows[0]["status"] = status
    for url in (PREVIEW, APPLY):
        assert _post(admin_client, url, _rows()).status_code == 409
    assert fake.tables["vendor_listings"].rows == []
    assert fake.tables["audit_log"].rows == []


def test_pending_kyc_vendor_is_allowed(admin_client: TestClient, fake: FakeSupabaseClient) -> None:
    fake.tables["vendors"].rows[0]["status"] = "pending_kyc"
    r = _post(admin_client, APPLY, _rows())
    assert r.status_code == 200, r.text
    assert r.json()["ok"] == 1


def test_unknown_vendor_is_404(admin_client: TestClient) -> None:
    url = "/admin/vendors/cccccccc-cccc-cccc-cccc-cccccccccccc/listing-pack"
    assert _post(admin_client, url, _rows()).status_code == 404


def test_over_500_rows_is_422(admin_client: TestClient) -> None:
    rows = [_valid_row(f"S{i}") for i in range(501)]
    assert _post(admin_client, PREVIEW, rows).status_code == 422


def test_overlong_cell_is_422(admin_client: TestClient) -> None:
    assert _post(admin_client, PREVIEW, _rows(title="x" * 2001)).status_code == 422


# --- photos ----------------------------------------------------------------


def test_photos_attached_in_order_and_idempotent(
    admin_client: TestClient, fake: FakeSupabaseClient
) -> None:
    rows = _rows(photo_public_ids="shops/a1;shops/a2")
    first = _post(admin_client, APPLY, rows)
    assert first.json()["rows"][0]["photos_attached"] == 2
    again = _post(admin_client, APPLY, rows)
    assert again.json()["rows"][0]["photos_attached"] == 0
    images = fake.tables["listing_images"].rows
    assert [(i["cloudinary_public_id"], i["position"]) for i in images] == [
        ("shops/a1", 1),
        ("shops/a2", 2),
    ]


@pytest.mark.parametrize("bad", ["../etc/passwd", "demo/seed-1", "x/demo/seed-1"])
def test_bad_or_demo_photo_blocks_row(
    admin_client: TestClient, fake: FakeSupabaseClient, bad: str
) -> None:
    r = _post(admin_client, APPLY, _rows(photo_public_ids=bad))
    assert r.json()["rejected"] == 1
    assert fake.tables["vendor_listings"].rows == []
    assert fake.tables["listing_images"].rows == []


def test_photo_must_carry_configured_prefix(
    admin_client: TestClient, fake: FakeSupabaseClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.settings import get_settings

    monkeypatch.setenv("CLOUDINARY_FOLDER_PREFIX", "staging")
    get_settings.cache_clear()
    try:
        bad = _post(admin_client, PREVIEW, _rows(photo_public_ids="shops/a1"))
        good = _post(admin_client, PREVIEW, _rows(photo_public_ids="staging/shops/a1"))
    finally:
        get_settings.cache_clear()
    assert bad.json()["rows"][0]["ok"] is False
    assert good.json()["rows"][0]["ok"] is True


def test_more_than_eight_photos_rejected(admin_client: TestClient) -> None:
    ids = ";".join(f"shops/p{i}" for i in range(9))
    r = _post(admin_client, PREVIEW, _rows(photo_public_ids=ids))
    assert r.json()["rows"][0]["ok"] is False


def test_photo_db_error_is_reported_per_row_not_500(
    admin_client: TestClient, fake: FakeSupabaseClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_a: Any, **_k: Any) -> int:
        raise RuntimeError("db down")

    monkeypatch.setattr("app.routers.admin_vendor_pack._attach_photos", boom)
    r = _post(admin_client, APPLY, _rows(photo_public_ids="shops/a1"))
    assert r.status_code == 200, r.text
    row = r.json()["rows"][0]
    assert row["ok"] is False and row["listing_id"]
    assert len(fake.tables["audit_log"].rows) == 1


def test_json_numbers_are_accepted_as_cell_values(
    admin_client: TestClient, fake: FakeSupabaseClient
) -> None:
    row: dict[str, Any] = {**_valid_row("SKU-N"), "price_ngwee": 2500, "stock_qty": 3}
    r = admin_client.post(APPLY, headers=_auth_headers(), json={"rows": [row]})
    assert r.status_code == 200, r.text
    assert r.json()["ok"] == 1


def test_booleans_and_nulls_stay_invalid(admin_client: TestClient) -> None:
    for bad in (True, None):
        row: dict[str, Any] = {**_valid_row("SKU-B"), "stock_qty": bad}
        r = admin_client.post(PREVIEW, headers=_auth_headers(), json={"rows": [row]})
        assert r.status_code == 422


def test_validation_errors_are_readable_not_raw_keys(admin_client: TestClient) -> None:
    r = _post(admin_client, PREVIEW, [_valid_row("SKU-Z", price_ngwee=0)])
    errors = r.json()["rows"][0]["errors"]
    assert errors and all("listings.import.errors." not in e for e in errors)


def test_missing_field_error_names_the_empty_columns(admin_client: TestClient) -> None:
    row = {**_valid_row("SKU-M"), "title": "", "condition": ""}
    r = _post(admin_client, PREVIEW, [row])
    errors = r.json()["rows"][0]["errors"]
    assert errors
    joined = " ".join(errors)
    assert "missing field" in joined
    assert "condition" in joined
    assert "title" in joined
