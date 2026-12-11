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

URL = f"/admin/vendors/{VENDOR_ID}/listing-pack"


@pytest.fixture
def fake() -> FakeSupabaseClient:
    from app.services.kyc.caps import clear_vendor_cap_cache

    clear_vendor_cap_cache()
    client = FakeSupabaseClient()
    client.tables["listing_images"] = FakeTable()
    return client


def _client(
    monkeypatch: pytest.MonkeyPatch, fake: FakeSupabaseClient, roles: frozenset[str]
) -> Generator[TestClient, None, None]:
    _mock_auth(monkeypatch)
    monkeypatch.setattr("app.core.auth._load_user_roles", lambda user_id, service_client: roles)
    wrapper = _mock_supabase(monkeypatch, fake)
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


def _rows(**extra: str) -> list[dict[str, str]]:
    return [{**_valid_row("SKU-1"), "status": "active", **extra}]


def test_non_admin_is_refused(vendor_only_client: TestClient) -> None:
    r = vendor_only_client.post(URL, headers=_auth_headers(), json={"rows": _rows()})
    assert r.status_code in (401, 403)


def test_dry_run_writes_nothing(admin_client: TestClient, fake: FakeSupabaseClient) -> None:
    r = admin_client.post(URL, headers=_auth_headers(), json={"rows": _rows()})
    assert r.status_code == 200, r.text
    assert r.json()["applied"] is False
    assert fake.tables["vendor_listings"].rows == []


def test_apply_forces_draft_even_when_file_says_active(
    admin_client: TestClient, fake: FakeSupabaseClient
) -> None:
    r = admin_client.post(URL + "?apply=true", headers=_auth_headers(), json={"rows": _rows()})
    assert r.status_code == 200, r.text
    assert r.json()["ok"] == 1
    assert [x["status"] for x in fake.tables["vendor_listings"].rows] == ["draft"]


def test_suspended_vendor_is_refused_and_untouched(
    admin_client: TestClient, fake: FakeSupabaseClient
) -> None:
    fake.tables["vendors"].rows[0]["status"] = "suspended"
    r = admin_client.post(URL + "?apply=true", headers=_auth_headers(), json={"rows": _rows()})
    assert r.status_code == 409
    assert fake.tables["vendor_listings"].rows == []


def test_vendor_id_in_file_is_ignored(admin_client: TestClient, fake: FakeSupabaseClient) -> None:
    other = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    r = admin_client.post(
        URL + "?apply=true", headers=_auth_headers(), json={"rows": _rows(vendor_id=other)}
    )
    assert r.status_code == 200, r.text
    assert {x["vendor_id"] for x in fake.tables["vendor_listings"].rows} == {VENDOR_ID}


def test_photos_attached_in_order_and_idempotent(
    admin_client: TestClient, fake: FakeSupabaseClient
) -> None:
    body: dict[str, Any] = {"rows": _rows(photo_public_ids="shops/a1;shops/a2")}
    first = admin_client.post(URL + "?apply=true", headers=_auth_headers(), json=body)
    assert first.json()["rows"][0]["photos_attached"] == 2
    again = admin_client.post(URL + "?apply=true", headers=_auth_headers(), json=body)
    assert again.json()["rows"][0]["photos_attached"] == 0
    images = fake.tables["listing_images"].rows
    assert [(i["cloudinary_public_id"], i["position"]) for i in images] == [
        ("shops/a1", 1),
        ("shops/a2", 2),
    ]


def test_bad_photo_id_blocks_row_not_half_loaded(
    admin_client: TestClient, fake: FakeSupabaseClient
) -> None:
    r = admin_client.post(
        URL + "?apply=true",
        headers=_auth_headers(),
        json={"rows": _rows(photo_public_ids="../etc/passwd")},
    )
    assert r.json()["rejected"] == 1
    assert fake.tables["vendor_listings"].rows == []


def test_more_than_eight_photos_rejected(admin_client: TestClient) -> None:
    ids = ";".join(f"shops/p{i}" for i in range(9))
    r = admin_client.post(URL, headers=_auth_headers(), json={"rows": _rows(photo_public_ids=ids)})
    assert r.json()["rows"][0]["ok"] is False
