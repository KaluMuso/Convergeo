"""Social picks: only real, in-stock listings from active vendors, real prices, no demo."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from app.routers.internal_n8n_social import build_social_picks, discount_pct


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
