"""Social picks: only real, in-stock listings from active vendors, real prices, no demo."""

from __future__ import annotations

import os
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from app.routers.internal_n8n_social import build_social_picks, discount_pct
from fastapi.testclient import TestClient


class _Table:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def select(self, *_a: Any, **_k: Any) -> _Table:
        return self

    def in_(self, *_a: Any, **_k: Any) -> _Table:
        return self

    def eq(self, *_a: Any, **_k: Any) -> _Table:
        return self

    def limit(self, *_a: Any, **_k: Any) -> _Table:
        return self

    def order(self, *_a: Any, **_k: Any) -> _Table:
        return self

    def execute(self) -> Any:
        return SimpleNamespace(data=self._rows)


class _Client:
    def __init__(self, tables: dict[str, list[dict[str, Any]]]) -> None:
        self._tables = tables
        self.client = self

    def table(self, name: str) -> _Table:
        return _Table(self._tables.get(name, []))


def _listing(i: str, vendor: str, **kw: Any) -> dict[str, Any]:
    return {
        "id": i,
        "vendor_id": vendor,
        "product_id": f"p{i}",
        "title_override": None,
        "price_ngwee": 125_000,
        "compare_at_ngwee": None,
        "stock_mode": "tracked",
        "stock_qty": 3,
        "wholesale": False,
        "status": "active",
        **kw,
    }


def _client(listings: list[dict[str, Any]], vendor_status: str = "active") -> _Client:
    ids = [row["id"] for row in listings]
    return _Client(
        {
            "vendors": [
                {"id": "v1", "slug": "a", "display_name": "A", "status": vendor_status},
                {"id": "v2", "slug": "b", "display_name": "B", "status": "active"},
            ],
            "vendor_listings": listings,
            "products": [
                {
                    "id": f"p{i}",
                    "name": f"Item {i}",
                    "slug": f"item-{i}",
                    "brand": None,
                    "status": "active",
                }
                for i in ids
            ],
            "listing_images": [
                {"listing_id": i, "cloudinary_public_id": f"shop/{i}", "position": 1} for i in ids
            ],
        }
    )


def _run(client: _Client, **kw: Any) -> dict[str, Any]:
    return build_social_picks(
        client, count=3, exclude=set(), cloud_name="demo-cloud", seed="x", **kw
    )


def test_suspended_vendor_listings_never_picked() -> None:
    out = _run(_client([_listing("1", "v1")], vendor_status="suspended"))
    assert out["items"] == []


def test_out_of_stock_unphotographed_and_demo_image_skipped() -> None:
    sold_out = _listing("1", "v2", stock_qty=0)
    ok = _listing("2", "v2")
    client = _client([sold_out, ok])
    out = _run(client)
    assert [i["listing_id"] for i in out["items"]] == ["2"]
    client._tables["listing_images"] = [
        {"listing_id": "2", "cloudinary_public_id": "demo/x", "position": 1}
    ]
    assert _run(client)["items"] == []


def test_real_price_discount_link_and_square_image() -> None:
    out = _run(_client([_listing("1", "v2", compare_at_ngwee=250_000)]))
    item = out["items"][0]
    assert item["price_display"] == "K1,250.00"
    assert item["discount_pct"] == 50 and item["compare_at_display"] == "K2,500.00"
    assert item["link"] == "https://vergeo5.com/en/p/item-1"
    assert "w_1080,h_1080" in item["image_url"] and item["image_url"].endswith("shop/1")


def test_excluded_ids_and_vendor_variety() -> None:
    rows = [_listing("1", "v1"), _listing("2", "v1"), _listing("3", "v2")]
    out = build_social_picks(_client(rows), count=2, exclude={"3"}, cloud_name="c", seed="x")
    assert {i["listing_id"] for i in out["items"]} == {"1", "2"}
    out = build_social_picks(_client(rows), count=2, exclude=set(), cloud_name="c", seed="x")
    vendors = {"v1" if i["listing_id"] in ("1", "2") else "v2" for i in out["items"]}
    assert vendors == {"v1", "v2"}


def test_no_discount_without_real_compare_at() -> None:
    assert discount_pct(100, None) is None
    assert discount_pct(100, 100) is None
    assert discount_pct(100, 50) is None
    assert discount_pct(75_000, 100_000) == 25


def test_paused_and_wholesale_listings_excluded() -> None:
    rows = [
        _listing("1", "v2", status="paused"),
        _listing("2", "v2", wholesale=True),
        _listing("3", "v2"),
    ]
    out = _run(_client(rows))
    assert [i["listing_id"] for i in out["items"]] == ["3"]


def test_inactive_product_excluded() -> None:
    client = _client([_listing("1", "v2"), _listing("2", "v2")])
    client._tables["products"][0]["status"] = "draft"
    out = _run(client)
    assert [i["listing_id"] for i in out["items"]] == ["2"]


def test_demo_and_synthetic_media_listing_excluded_like_public_catalog() -> None:
    client = _client([_listing("1", "v2"), _listing("2", "v2"), _listing("3", "v2")])
    client._tables["listing_images"] = [
        {"listing_id": "1", "cloudinary_public_id": "demo/a", "position": 1},
        {"listing_id": "2", "cloudinary_public_id": "shop/2", "position": 1},
        {"listing_id": "2", "cloudinary_public_id": "demo/b", "position": 2},
        {"listing_id": "3", "cloudinary_public_id": "shop/3", "position": 1},
    ]
    out = _run(client)
    assert [i["listing_id"] for i in out["items"]] == ["3"]


_TOKEN = "dev-internal-n8n"


@pytest.fixture
def social_client() -> Iterator[TestClient]:
    os.environ["INTERNAL_N8N_TOKEN"] = _TOKEN
    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: _client([_listing("1", "v2")])
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


class TestPicksEndpoint:
    def test_missing_token_returns_401(self, social_client: TestClient) -> None:
        response = social_client.get("/internal/n8n/social/picks")
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthorized"

    def test_wrong_token_returns_401(self, social_client: TestClient) -> None:
        response = social_client.get(
            "/internal/n8n/social/picks", headers={"X-Internal-Token": "wrong-token"}
        )
        assert response.status_code == 401

    @pytest.mark.parametrize("count", ["0", "7"])
    def test_count_out_of_range_returns_422(self, social_client: TestClient, count: str) -> None:
        response = social_client.get(
            f"/internal/n8n/social/picks?count={count}", headers={"X-Internal-Token": _TOKEN}
        )
        assert response.status_code == 422

    def test_valid_token_returns_items(
        self, social_client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "app.settings.get_settings",
            lambda: SimpleNamespace(cloudinary_cloud_name="demo-cloud"),
        )
        response = social_client.get(
            "/internal/n8n/social/picks?count=1", headers={"X-Internal-Token": _TOKEN}
        )
        assert response.status_code == 200
        assert [i["listing_id"] for i in response.json()["items"]] == ["1"]
