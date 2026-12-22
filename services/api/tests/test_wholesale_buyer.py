"""Wholesale buyer surface (flag ``wholesale_buyer``) — money + visibility paths.

Flag OFF must equal the old behaviour exactly (retail-only, wholesale hidden).
Flag ON: only a verified business buyer is priced wholesale; browse is public
but hides retail, inactive, demo and non-active-vendor listings.
"""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any, cast

import pytest
from app.deps import get_supabase_client
from app.errors import AppError
from app.main import create_app
from app.routers import cart as cart_router
from app.routers.checkout import _rederive_line_prices
from app.services.business.access import BusinessAccess, get_business_access
from app.services.wholesale.access import wholesale_pricing_eligible
from app.services.wholesale.catalog import best_price_ngwee, normalise_tiers
from app.services.wholesale.flag import wholesale_buyer_enabled
from fastapi.testclient import TestClient

USER = "11111111-1111-1111-1111-111111111111"
VENDOR = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
WS = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
RETAIL = "cccccccc-cccc-cccc-cccc-cccccccccccc"
DEMO = "dddddddd-dddd-dddd-dddd-dddddddddddd"
PAUSED = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"


class _Q:
    def __init__(self, store: dict[str, list[dict[str, Any]]], table: str) -> None:
        self.store, self.table_name = store, table
        self.filters: list[tuple[str, str, Any]] = []
        self.single = False
        self.window: tuple[int, int] | None = None

    def select(self, *_a: Any, **_k: Any) -> _Q:
        return self

    def eq(self, col: str, val: Any) -> _Q:
        self.filters.append(("eq", col, val))
        return self

    def in_(self, col: str, vals: list[Any]) -> _Q:
        self.filters.append(("in", col, list(vals)))
        return self

    def order(self, *_a: Any, **_k: Any) -> _Q:
        return self

    def limit(self, *_a: Any) -> _Q:
        return self

    def range(self, start: int, end: int) -> _Q:
        self.window = (start, end)
        return self

    def maybe_single(self) -> _Q:
        self.single = True
        return self

    def execute(self) -> Any:
        rows = list(self.store.get(self.table_name, []))
        for op, col, val in self.filters:
            if "." in col:
                parent, child = col.split(".", 1)
                rows = [r for r in rows if (r.get(parent) or {}).get(child) == val]
            elif op == "eq":
                rows = [r for r in rows if r.get(col) == val]
            else:
                rows = [r for r in rows if r.get(col) in val]
        if self.window is not None:
            rows = rows[self.window[0] : self.window[1] + 1]
        if self.single:
            return SimpleNamespace(data=rows[0] if rows else None)
        return SimpleNamespace(data=rows)


class _Client:
    def __init__(self, store: dict[str, list[dict[str, Any]]]) -> None:
        self.store = store

    def table(self, name: str) -> _Q:
        return _Q(self.store, name)


class _Service:
    def __init__(self, store: dict[str, list[dict[str, Any]]]) -> None:
        self.client = _Client(store)


def _listing(
    lid: str, *, wholesale: bool = True, status: str = "active", **kw: Any
) -> dict[str, Any]:
    return {
        "id": lid,
        "vendor_id": VENDOR,
        "product_id": None,
        "title_override": f"Item {lid[:4]}",
        "price_ngwee": 50_000,
        "moq": 10,
        "price_tiers": [
            {"min_qty": 50, "price_ngwee": 40_000},
            {"min_qty": 20, "price_ngwee": 45_000},
            {"min_qty": 0, "price_ngwee": 1},  # junk: dropped
            {"min_qty": "x", "price_ngwee": 5},  # junk: dropped
        ],
        "product_class": "A",
        "stock_mode": "tracked",
        "stock_qty": 500,
        "min_steps": 1,
        "fulfilment_mode": "stocked",
        "vendor_capacity_per_week": None,
        "sale_unit": "each",
        "status": status,
        "wholesale": wholesale,
        "created_at": "2026-12-01T00:00:00Z",
        "vendors": {"id": VENDOR, "slug": "acme", "display_name": "Acme", "status": "active"},
        "products": None,
        "listing_images": [{"cloudinary_public_id": f"real/{lid[:4]}", "position": 1}],
        **kw,
    }


def _store(flag: bool | None, *, buyer: str | None = None) -> dict[str, list[dict[str, Any]]]:
    store: dict[str, list[dict[str, Any]]] = {
        "feature_flags": [] if flag is None else [{"flag": "wholesale_buyer", "enabled": flag}],
        "business_buyers": [{"user_id": USER, "status": buyer}] if buyer else [],
        "vendor_listings": [
            _listing(WS),
            _listing(RETAIL, wholesale=False),
            _listing(PAUSED, status="paused"),
            _listing(DEMO),
        ],
        "listing_images": [
            {"listing_id": WS, "cloudinary_public_id": "real/ws"},
            {"listing_id": DEMO, "cloudinary_public_id": "demo/seed"},
        ],
    }
    return store


# --- flag ------------------------------------------------------------------
@pytest.mark.parametrize("flag", [None, False])
def test_flag_missing_or_false_is_off(flag: bool | None) -> None:
    assert wholesale_buyer_enabled(_Service(_store(flag))) is False


def test_flag_read_error_fails_closed() -> None:
    class Boom:
        @property
        def client(self) -> Any:
            raise RuntimeError("db down")

    assert wholesale_buyer_enabled(Boom()) is False
    assert wholesale_pricing_eligible(Boom(), USER) is False


# --- pricing eligibility (the money seam) -----------------------------------
@pytest.mark.parametrize(
    ("flag", "buyer", "user", "expected"),
    [
        (True, "verified", USER, True),
        (False, "verified", USER, False),  # flag off: verified buyer still retail
        (None, "verified", USER, False),
        (True, "pending", USER, False),
        (True, "rejected", USER, False),
        (True, "suspended", USER, False),
        (True, None, USER, False),
        (True, "verified", None, False),  # guest
    ],
)
def test_pricing_eligibility_matrix(
    flag: bool | None, buyer: str | None, user: str | None, expected: bool
) -> None:
    assert wholesale_pricing_eligible(_Service(_store(flag, buyer=buyer)), user) is expected


def test_cart_seam_uses_the_same_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        cart_router, "get_service_client", lambda: _Service(_store(True, buyer="verified"))
    )
    assert cart_router._business_eligible_for_user(USER) is True
    assert cart_router._business_eligible_for_user(None) is False
    monkeypatch.setattr(
        cart_router, "get_service_client", lambda: _Service(_store(False, buyer="verified"))
    )
    assert cart_router._business_eligible_for_user(USER) is False


def test_cart_seam_fails_closed_when_service_client_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _boom() -> Any:
        raise RuntimeError("no service client")

    monkeypatch.setattr(cart_router, "get_service_client", _boom)
    assert cart_router._business_eligible_for_user(USER) is False


def _line(qty: int, price: int) -> dict[str, Any]:
    return {"id": "i1", "listing_id": WS, "qty": qty, "unit_price_ngwee": price, "wholesale": True}


def _listing_terms() -> dict[str, Any]:
    return {k: v for k, v in _listing(WS).items() if k != "listing_images"}


def test_checkout_prices_tier_for_eligible_buyer() -> None:
    service = _Service(_store(True, buyer="verified"))
    items = _rederive_line_prices(
        [_line(50, 40_000)],
        {WS: _listing_terms()},
        business_eligible=True,
        service=cast(Any, service),
        customer_id=USER,
    )
    assert items[0]["unit_price_ngwee"] == 40_000


def test_checkout_rejects_below_moq_for_eligible_buyer() -> None:
    with pytest.raises(AppError) as exc:
        _rederive_line_prices(
            [_line(3, 50_000)],
            {WS: _listing_terms()},
            business_eligible=True,
            service=cast(Any, _Service(_store(True, buyer="verified"))),
            customer_id=USER,
        )
    assert exc.value.details["conflicts"][0]["code"] == "cart.moq_violation"


def test_checkout_blocks_wholesale_for_ineligible_buyer() -> None:
    with pytest.raises(AppError) as exc:
        _rederive_line_prices(
            [_line(50, 40_000)],
            {WS: _listing_terms()},
            business_eligible=False,
            service=cast(Any, _Service(_store(True))),
            customer_id=USER,
        )
    assert exc.value.details["conflicts"][0]["code"] == "cart.listing_unavailable"


# --- tier shaping ------------------------------------------------------------
def test_tiers_sorted_deduped_junk_dropped() -> None:
    assert normalise_tiers(_listing(WS)["price_tiers"]) == [
        {"min_qty": 20, "price_ngwee": 45_000},
        {"min_qty": 50, "price_ngwee": 40_000},
    ]
    assert normalise_tiers(None) == []
    assert best_price_ngwee(50_000, normalise_tiers(_listing(WS)["price_tiers"])) == 40_000


# --- HTTP ---------------------------------------------------------------------
@pytest.fixture
def make_client() -> Iterator[Any]:
    apps: list[Any] = []

    def _make(flag: bool | None, *, buyer: str | None = None, eligible: bool = False) -> TestClient:
        app = create_app()
        service = _Service(_store(flag, buyer=buyer))
        app.dependency_overrides[get_supabase_client] = lambda: service
        app.dependency_overrides[get_business_access] = lambda: BusinessAccess(
            user_id=USER if buyer else None, status=buyer, eligible=eligible
        )
        apps.append(app)
        return TestClient(app)

    yield _make
    for app in apps:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("flag", [None, False])
def test_supplies_404_when_flag_off(make_client: Any, flag: bool | None) -> None:
    client = make_client(flag)
    assert client.get("/supplies").status_code == 404
    assert client.get(f"/supplies/{WS}").status_code == 404


def test_supplies_list_shows_only_public_wholesale(make_client: Any) -> None:
    body = make_client(True).get("/supplies").json()
    assert [i["id"] for i in body["items"]] == [WS]
    item = body["items"][0]
    assert item["moq"] == 10
    assert item["best_price_ngwee"] == 40_000
    assert item["tiers"] == [
        {"min_qty": 20, "price_ngwee": 45_000},
        {"min_qty": 50, "price_ngwee": 40_000},
    ]


def test_supply_detail_hides_retail_paused_demo_with_one_404(make_client: Any) -> None:
    client = make_client(True)
    bodies = set()
    for lid in (RETAIL, PAUSED, DEMO, "ffffffff-ffff-ffff-ffff-ffffffffffff"):
        res = client.get(f"/supplies/{lid}")
        assert res.status_code == 404
        bodies.add(str(res.json().get("error", res.json()).get("code")))
    assert len(bodies) == 1  # hidden and absent are indistinguishable


@pytest.mark.parametrize(
    ("buyer", "eligible"), [(None, False), ("pending", False), ("verified", True)]
)
def test_supply_detail_can_buy_only_for_verified(
    make_client: Any, buyer: str | None, eligible: bool
) -> None:
    res = make_client(True, buyer=buyer, eligible=eligible).get(f"/supplies/{WS}")
    assert res.status_code == 200
    assert res.json()["can_buy"] is eligible
    assert res.headers["cache-control"] == "private, no-store"


# --- pickup-locations (BuyBox gate) must not 404 for the wholesale buyer ------
def test_pickup_locations_resolves_wholesale_listing_only_for_eligible_buyer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.routers import products as products_router
    from app.services.wholesale.access import get_wholesale_buyer

    seen: list[bool] = []

    def _fetch(listing_id: str, *, business_eligible: bool = False) -> dict[str, Any]:
        seen.append(business_eligible)
        if not business_eligible:
            raise AppError("cart.listing_not_found", "Listing not found", 404)
        return {"id": listing_id}

    monkeypatch.setattr(products_router, "fetch_listing", _fetch)
    monkeypatch.setattr(products_router, "is_branch_tracked", lambda _lid: False)

    for eligible in (True, False):
        app = create_app()
        app.dependency_overrides[get_supabase_client] = lambda: _Service(_store(True))
        app.dependency_overrides[get_wholesale_buyer] = lambda e=eligible: e
        res = TestClient(app).get(f"/products/listings/{WS}/pickup-locations")
        assert res.status_code == (200 if eligible else 404)
    assert seen == [True, False]


# --- commission: wholesale lines pay the published supplies rate, never stacked --
def _commission(*, wholesale: bool, override: tuple[int, str | None] | None = None) -> Any:
    from app.services.commissions.engine import compute_order_commission
    from app.services.orders.create import CartLineInput, _build_commission_snapshot

    line = CartLineInput(
        cart_item_id="ci1",
        listing_id=WS,
        vendor_id=VENDOR,
        qty=50,
        unit_price_ngwee=40_000,
        title_snapshot="Carton",
        wholesale=wholesale,
    )
    snap = _build_commission_snapshot(
        lines=[line],
        commission_keys={WS: "electronics"},
        commission_rates={"electronics": 800, "supplies": 300, "default": 800},
        vendor_override=override,
    )
    return snap, compute_order_commission(snap)


def test_wholesale_line_commission_is_exactly_the_supplies_rate() -> None:
    snap, result = _commission(wholesale=True)
    assert snap["lines"][0]["category_key"] == "supplies"
    assert snap["lines"][0]["rate_bps"] == 300
    assert "wholesale" not in snap["lines"][0]  # engine +300 stack cannot apply
    assert result.lines[0].effective_rate_bps == 300
    assert result.commission_ngwee == 2_000_000 * 300 // 10_000  # 3% of K20,000


def test_k20000_wholesale_order_pays_k600_flat_three_percent() -> None:
    # 50 cartons x K400 = K20,000 (2,000,000 ngwee). The category rate is 8%; a
    # wholesale line must pay the published 3% supplies rate = K600 (60,000 ngwee),
    # not 8% (K1,600) and not 3 points on top of the category rate (11% = K2,200).
    snap, result = _commission(wholesale=True)
    assert result.gross_ngwee == 2_000_000
    assert result.commission_ngwee == 60_000
    assert result.lines[0].commission_ngwee == 60_000
    assert result.lines[0].effective_rate_bps == 300
    assert result.lines[0].wholesale is False  # the engine +300 stack never ran
    assert snap["rate_bps"] == 300


def test_k20000_wholesale_checkout_to_release_pays_k600() -> None:
    """Real checkout snapshot builder -> persisted JSON -> escrow-release maths.

    Uses the production ``_load_commission_rates`` row shape (``commission_rates`` table
    seeds ``supplies`` = 300 bps), ``_build_commission_snapshot`` (what
    ``create_orders_atomic`` stores in ``orders.commission_snapshot``) and
    ``compute_release_amounts`` (what escrow release reads). K20,000 must pay K600.
    """
    import json

    from app.services.escrow.release_accounting import compute_release_amounts
    from app.services.orders.create import (
        CartLineInput,
        _build_commission_snapshot,
        _load_commission_rates,
    )

    class _Rates:
        def table(self, _name: str) -> _Rates:
            return self

        def select(self, *_a: Any) -> _Rates:
            return self

        def execute(self) -> Any:
            rows = [("electronics", 800), ("supplies", 300), ("default", 800)]
            return type("R", (), {"data": [{"category_key": k, "rate_bps": v} for k, v in rows]})()

    rates = _load_commission_rates(_Rates())
    assert rates["supplies"] == 300
    line = CartLineInput(
        cart_item_id="ci1",
        listing_id=WS,
        vendor_id=VENDOR,
        qty=50,
        unit_price_ngwee=40_000,
        title_snapshot="Carton",
        wholesale=True,
    )
    stored = json.loads(
        json.dumps(
            _build_commission_snapshot(
                lines=[line], commission_keys={WS: "electronics"}, commission_rates=rates
            )
        )
    )
    amounts = compute_release_amounts(
        order_id="ord-1", gross_ngwee=2_000_000, commission_snapshot=stored
    )
    assert amounts.commission_ngwee == 60_000  # K600 = flat 3% of K20,000
    assert amounts.net_ngwee == 1_940_000


def test_retail_line_commission_unchanged() -> None:
    snap, result = _commission(wholesale=False)
    assert snap["lines"][0]["category_key"] == "electronics"
    assert result.lines[0].effective_rate_bps == 800


def test_vendor_override_still_wins_on_wholesale_line() -> None:
    _, result = _commission(wholesale=True, override=(0, "ovr-1"))
    assert result.commission_ngwee == 0


def test_supplies_hide_listing_of_unapproved_canonical_product(make_client: Any) -> None:
    store = _store(True)
    pending = _listing("99999999-9999-9999-9999-999999999999")
    pending["products"] = {"name": "Pending item", "status": "pending"}
    approved = _listing("88888888-8888-8888-8888-888888888888")
    approved["products"] = {"name": "Approved item", "status": "active"}
    store["vendor_listings"] += [pending, approved]
    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: _Service(store)
    app.dependency_overrides[get_business_access] = lambda: BusinessAccess(None, None, False)
    client = TestClient(app)
    ids = [i["id"] for i in client.get("/supplies").json()["items"]]
    assert "99999999-9999-9999-9999-999999999999" not in ids
    assert "88888888-8888-8888-8888-888888888888" in ids
    assert client.get("/supplies/99999999-9999-9999-9999-999999999999").status_code == 404


def test_list_supplies_pages_past_the_scan_batch_and_filtered_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.wholesale import catalog

    monkeypatch.setattr(catalog, "SUPPLIES_MAX_ROWS", 2)
    ids = [f"{n:08d}-0000-0000-0000-000000000000" for n in range(1, 8)]
    hidden = {ids[1], ids[2], ids[3]}  # demo rows interleaved: whole batch hidden
    store = _store(True)
    store["vendor_listings"] = [_listing(i) for i in ids]
    store["listing_images"] = [
        {"listing_id": i, "cloudinary_public_id": "demo/seed" if i in hidden else "real/x"}
        for i in ids
    ]
    client = _Client(store)
    seen: list[str] = []
    cursor: int | None = 0
    for _ in range(10):
        page, cursor = catalog.list_supplies(client, cursor=cursor or 0, limit=2)
        seen.extend(i["id"] for i in page)
        if cursor is None:
            break
    assert seen == [i for i in ids if i not in hidden]
