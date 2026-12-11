"""#1336 / #1343 / #1367: listing product-class policy, form defaults, admin mount."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pytest
from app.main import create_app
from app.services.kyc.caps import clear_vendor_cap_cache
from fastapi.testclient import TestClient
from tests.test_listing_create import (
    USER_ID,
    FakeSupabaseClient,
    _apply_supabase_overrides,
    _auth_headers,
    _base_payload,
    _mock_supabase,
    _seed_base,
)


@pytest.fixture(autouse=True)
def block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def reject_connection(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("Listing policy tests must not open network connections")

    monkeypatch.setattr("socket.socket.connect", reject_connection)
    monkeypatch.setattr("socket.create_connection", reject_connection)


def _mock_auth(
    monkeypatch: pytest.MonkeyPatch,
    *,
    db_roles: frozenset[str] = frozenset({"vendor"}),
    token_roles: list[str] | None = None,
) -> None:
    claims: dict[str, Any] = {"sub": USER_ID, "exp": 9_999_999_999}
    if token_roles is not None:
        claims["app_metadata"] = {"roles": token_roles}
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: claims,
    )
    monkeypatch.setattr(
        "app.core.auth._load_user_roles",
        lambda user_id, service_client: db_roles,
    )


@pytest.fixture
def fake_client() -> FakeSupabaseClient:
    clear_vendor_cap_cache()
    client = FakeSupabaseClient()
    _seed_base(client)
    client.tables["products"].rows[0]["product_class"] = "B"
    return client


@pytest.fixture
def listing_client(
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> Generator[TestClient, None, None]:
    _mock_auth(monkeypatch)
    service_wrapper = _mock_supabase(monkeypatch, fake_client)
    app = create_app()
    _apply_supabase_overrides(app, service_wrapper)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    app.dependency_overrides.clear()


def test_vendor_cannot_attach_staff_only_product_class(
    listing_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(product_class="D"),
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "staff_only_product_class"
    assert fake_client.tables["vendor_listings"].rows == []


def test_vendor_attach_product_class_must_match_canonical(
    listing_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(product_class="A"),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "attach_product_class_mismatch"
    assert fake_client.tables["vendor_listings"].rows == []


def test_form_policy_defaults_quick_list_to_d_for_vendors(
    listing_client: TestClient,
) -> None:
    response = listing_client.get("/vendor/listings/form-policy", headers=_auth_headers())
    assert response.status_code == 200
    body = response.json()
    assert body["can_pick_product_class"] is False
    assert body["quick_list_default_product_class"] == "D"


def test_form_policy_honours_moderator_role_from_verified_claims(
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    _mock_auth(
        monkeypatch,
        db_roles=frozenset({"vendor"}),
        token_roles=["vendor", "moderator"],
    )
    service_wrapper = _mock_supabase(monkeypatch, fake_client)
    app = create_app()
    _apply_supabase_overrides(app, service_wrapper)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/vendor/listings/form-policy", headers=_auth_headers())
        assert response.status_code == 200
        body = response.json()
        assert body["can_pick_product_class"] is True
        assert body["quick_list_default_product_class"] == "C"
    app.dependency_overrides.clear()


def test_admin_health_route_exposed_once_in_openapi() -> None:
    schema = create_app().openapi()
    admin_health_paths = [path for path in schema.get("paths", {}) if path == "/admin/health"]
    assert admin_health_paths == ["/admin/health"]


def test_admin_openapi_operation_ids_are_unique() -> None:
    schema = create_app().openapi()
    operation_ids: list[str] = []
    for path, path_item in schema.get("paths", {}).items():
        if not path.startswith("/admin") or not isinstance(path_item, dict):
            continue
        for operation in path_item.values():
            if isinstance(operation, dict) and "operationId" in operation:
                operation_ids.append(str(operation["operationId"]))
    assert operation_ids
    assert len(operation_ids) == len(set(operation_ids))