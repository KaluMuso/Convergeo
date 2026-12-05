"""W8 vendor offers API — authz, validation, abuse caps, rate limit, flag gate."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any, ClassVar
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from app.schemas.offers import OfferWriteRequest
from fastapi.testclient import TestClient

USER_A = "11111111-1111-4111-8111-111111111111"
USER_B = "22222222-2222-4222-8222-222222222222"
VENDOR_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
VENDOR_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
LA1 = "a1000000-0000-4000-8000-000000000001"
LA2 = "a2000000-0000-4000-8000-000000000002"
LA3 = "a3000000-0000-4000-8000-000000000003"
LB1 = "b1000000-0000-4000-8000-000000000001"
SERVICE_A = "5a000000-0000-4000-8000-000000000001"
SERVICE_BOOKABLE = "5b000000-0000-4000-8000-000000000002"


class FakeQuery:
    def __init__(self, table: FakeTable) -> None:
        self.table = table
        self.filters: list[tuple[str, str, Any]] = []
        self.op = "select"
        self.payload: Any = None
        self.single = False
        self.order_by: tuple[str, bool] | None = None

    def select(self, *_a: Any, **_k: Any) -> FakeQuery:
        return self

    def eq(self, col: str, val: Any) -> FakeQuery:
        self.filters.append(("eq", col, val))
        return self

    def neq(self, col: str, val: Any) -> FakeQuery:
        self.filters.append(("neq", col, val))
        return self

    def in_(self, col: str, vals: list[Any]) -> FakeQuery:
        self.filters.append(("in", col, list(vals)))
        return self

    def lte(self, *_a: Any) -> FakeQuery:
        return self

    def order(self, col: str, *, desc: bool = False) -> FakeQuery:
        self.order_by = (col, desc)
        return self

    def maybe_single(self) -> FakeQuery:
        self.single = True
        return self

    def insert(self, payload: Any) -> FakeQuery:
        self.op, self.payload = "insert", payload
        return self

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        self.op, self.payload = "update", payload
        return self

    def delete(self) -> FakeQuery:
        self.op = "delete"
        return self

    def _match(self, row: dict[str, Any]) -> bool:
        for op, col, val in self.filters:
            if op == "eq" and row.get(col) != val:
                return False
            if op == "neq" and row.get(col) == val:
                return False
            if op == "in" and row.get(col) not in val:
                return False
        return True

    def execute(self) -> MagicMock:
        rows = self.table.rows
        if self.op == "insert":
            payloads = self.payload if isinstance(self.payload, list) else [self.payload]
            out = []
            for p in payloads:
                row = {"id": str(uuid4()), "gift_stock_reserved": 0, **p}
                rows.append(row)
                out.append(row)
            return MagicMock(data=out)
        matched = [r for r in rows if self._match(r)]
        if self.op == "update":
            for r in matched:
                r.update(self.payload)
            return MagicMock(data=matched)
        if self.op == "delete":
            self.table.rows = [r for r in rows if not self._match(r)]
            return MagicMock(data=matched)
        if self.order_by:
            col, desc = self.order_by
            matched = sorted(matched, key=lambda r: str(r.get(col) or ""), reverse=desc)
        if self.single:
            return MagicMock(data=matched[0] if matched else None)
        return MagicMock(data=matched)


class FakeTable:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(FakeQuery(self), name)


class FakeClient:
    def __init__(self) -> None:
        self.tables: dict[str, FakeTable] = {}
        self.rpc_calls: list[tuple[str, dict[str, Any]]] = []

    def table(self, name: str) -> FakeTable:
        return self.tables.setdefault(name, FakeTable())

    #: Rows the SQL function offer_open_service_bookings would return (set per test).
    open_bookings: ClassVar[list[dict[str, Any]]] = []

    def rpc(self, name: str, params: dict[str, Any]) -> MagicMock:
        """Python stand-in for offer_guarded_write / offer_open_service_bookings."""
        call = MagicMock()
        if name == "offer_open_service_bookings":
            call.execute.return_value = MagicMock(data=list(self.open_bookings))
            return call
        assert name == "offer_guarded_write"
        offers = self.table("offers").rows
        row = next(
            (
                r
                for r in offers
                if r["id"] == params["p_offer_id"]
                and params["p_vendor_id"] in (None, r.get("vendor_id"))
            ),
            None,
        )

        def run() -> MagicMock:
            if row is None:
                raise RuntimeError("OFFER_NOT_FOUND")
            open_n = 0
            if row.get("offer_type") == "bundle":
                open_n = len(self.open_bookings)
                if params["p_enforce"] and open_n:
                    raise RuntimeError("OFFER_OPEN_SERVICE_BOOKINGS")
            row.update(params["p_patch"])
            if params["p_items"] is not None:
                items = self.table("offer_items")
                items.rows = [r for r in items.rows if r.get("offer_id") != row["id"]]
                items.rows.extend({"id": str(uuid4()), **i} for i in params["p_items"])
            return MagicMock(data=open_n)

        call.execute.side_effect = run
        self.rpc_calls.append((name, params))
        return call


@pytest.fixture
def fake() -> FakeClient:
    client = FakeClient()
    client.table("feature_flags").rows.append({"flag": "bundles", "enabled": True})
    client.table("platform_config").rows.append({"key": "bundles_max_discount_pct", "value": 80})
    client.table("vendors").rows.extend(
        [
            {
                "id": VENDOR_A,
                "owner_user_id": USER_A,
                "status": "active",
                "display_name": "Shop A",
            },
            {
                "id": VENDOR_B,
                "owner_user_id": USER_B,
                "status": "active",
                "display_name": "Shop B",
            },
        ]
    )
    client.table("vendor_listings").rows.extend(
        [
            {
                "id": LA1,
                "vendor_id": VENDOR_A,
                "price_ngwee": 10_000,
                "status": "active",
                "title_override": "Kit",
            },
            {
                "id": LA2,
                "vendor_id": VENDOR_A,
                "price_ngwee": 2_000,
                "status": "active",
                "title_override": "Brush",
            },
            {
                "id": LA3,
                "vendor_id": VENDOR_A,
                "price_ngwee": 1_000,
                "status": "removed",
                "title_override": "Old",
            },
            {
                "id": LB1,
                "vendor_id": VENDOR_B,
                "price_ngwee": 5_000,
                "status": "active",
                "title_override": "Theirs",
            },
        ]
    )
    client.table("services").rows.append(
        {
            "id": SERVICE_A,
            "vendor_id": VENDOR_A,
            "title": "Facial",
            "status": "active",
            "from_price_ngwee": 15_000,
        }
    )
    client.table("services").rows.append(
        {
            "id": SERVICE_BOOKABLE,
            "vendor_id": VENDOR_A,
            "title": "Photo shoot",
            "status": "active",
            "from_price_ngwee": 10_000,
            "bookable": True,
            "booking_price_ngwee": 20_000,
        }
    )
    return client


@pytest.fixture
def rate_calls() -> list[str]:
    return []


@pytest.fixture
def api(
    monkeypatch: pytest.MonkeyPatch, fake: FakeClient, rate_calls: list[str]
) -> Generator[TestClient, None, None]:
    def verify(token: str, settings: Any) -> dict[str, Any]:
        return {"sub": USER_A if token == "a" else USER_B, "exp": 9_999_999_999}

    monkeypatch.setattr("app.core.auth.verify_supabase_jwt", verify)
    monkeypatch.setattr(
        "app.core.auth._load_user_roles", lambda uid, service_client: frozenset({"vendor"})
    )

    def bump(**kwargs: Any) -> tuple[bool, int]:
        rate_calls.append(kwargs["scope"])
        return (len(rate_calls) <= 100, 30)

    monkeypatch.setattr("app.routers.vendor_offers.bump_rate_counter", bump)
    wrapper = MagicMock()
    wrapper.client = fake
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: wrapper)
    monkeypatch.setattr("app.supabase_client.get_supabase_service_client", lambda: wrapper)
    monkeypatch.setattr("app.core.admin_audit.get_supabase_service_client", lambda: wrapper)
    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: wrapper
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    app.dependency_overrides.clear()


def H(who: str = "a") -> dict[str, str]:
    return {"Authorization": f"Bearer {who}"}


def bundle_body(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "offer_type": "bundle",
        "title": "Kit + brush",
        "status": "active",
        "bundle_pricing": "addon_percent_off",
        "addon_percent_off": 75,
        "items": [
            {"role": "anchor", "item_kind": "product", "ref_id": LA1},
            {"role": "addon", "item_kind": "product", "ref_id": LA2},
        ],
    }
    body.update(over)
    return body


def bxgy_body(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "offer_type": "bxgy",
        "title": "Buy 2 get 1",
        "status": "active",
        "buy_qty": 2,
        "get_qty": 1,
        "gift_stock_total": 10,
        "items": [
            {"role": "trigger", "item_kind": "product", "ref_id": LA1},
            {"role": "reward", "item_kind": "product", "ref_id": LA2},
        ],
    }
    body.update(over)
    return body


def test_create_list_and_preview(api: TestClient, rate_calls: list[str]) -> None:
    res = api.post("/vendor/offers", json=bundle_body(), headers=H())
    assert res.status_code == 201, res.text
    offer = res.json()
    assert offer["vendor_id"] == VENDOR_A
    assert [i["ref_id"] for i in offer["items"]] == [LA1, LA2]
    assert "vendor_offers_write" in rate_calls
    listed = api.get("/vendor/offers", headers=H()).json()
    assert [o["id"] for o in listed["items"]] == [offer["id"]]
    assert listed["max_discount_pct"] == 80
    preview = api.post("/vendor/offers/preview", json=bundle_body(), headers=H()).json()
    assert preview["applies"] is True
    assert preview["list_total_ngwee"] == 12_000
    assert preview["savings_ngwee"] == 1_500
    assert preview["pay_ngwee"] == 10_500


def test_vendor_b_cannot_read_edit_or_archive_vendor_a_offer(api: TestClient) -> None:
    offer_id = api.post("/vendor/offers", json=bundle_body(), headers=H()).json()["id"]
    assert api.get(f"/vendor/offers/{offer_id}", headers=H("b")).status_code == 404
    patched = api.patch(
        f"/vendor/offers/{offer_id}", json=bundle_body(title="mine"), headers=H("b")
    )
    assert patched.status_code == 404
    assert api.delete(f"/vendor/offers/{offer_id}", headers=H("b")).status_code == 404
    assert api.get(f"/vendor/offers/{offer_id}", headers=H()).json()["title"] == "Kit + brush"
    assert api.get("/vendor/offers", headers=H("b")).json()["items"] == []


def test_foreign_item_is_forbidden(api: TestClient) -> None:
    body = bundle_body(
        items=[
            {"role": "anchor", "item_kind": "product", "ref_id": LA1},
            {"role": "addon", "item_kind": "product", "ref_id": LB1},
        ]
    )
    res = api.post("/vendor/offers", json=body, headers=H())
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "offers.item_forbidden"


def test_removed_listing_is_refused(api: TestClient) -> None:
    body = bundle_body(
        items=[
            {"role": "anchor", "item_kind": "product", "ref_id": LA1},
            {"role": "addon", "item_kind": "product", "ref_id": LA3},
        ]
    )
    res = api.post("/vendor/offers", json=body, headers=H())
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "offers.item_unavailable"


def test_discount_over_admin_cap_is_refused(api: TestClient) -> None:
    res = api.post("/vendor/offers", json=bundle_body(addon_percent_off=90), headers=H())
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "offers.discount_too_large"


def test_fixed_price_must_save(api: TestClient) -> None:
    body = bundle_body(
        bundle_pricing="fixed_price", addon_percent_off=None, bundle_price_ngwee=12_000
    )
    res = api.post("/vendor/offers", json=body, headers=H())
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "offers.no_saving"


@pytest.mark.parametrize(
    "body",
    [
        bundle_body(addon_percent_off=None),  # missing pricing field
        bundle_body(bundle_price_ngwee=1.5),  # float money
        bundle_body(bundle_price_ngwee="100"),  # string money
        bundle_body(buy_n=3),  # field of another type
        {
            "offer_type": "bxgy",
            "title": "x",
            "buy_qty": 2,
            "get_qty": 1,
            "items": [{"role": "trigger", "item_kind": "product", "ref_id": LA1}],
        },  # no reward
        {
            "offer_type": "buy_n_pay_m",
            "title": "x",
            "buy_n": 2,
            "pay_m": 2,
            "items": [{"role": "eligible", "item_kind": "product", "ref_id": LA1}],
        },
        bundle_body(items=[{"role": "anchor", "item_kind": "product", "ref_id": "nope"}]),
        bundle_body(per_customer_limit=0),  # limit below 1
        bundle_body(per_customer_limit=1001),  # above the DB check
        bundle_body(per_customer_limit="2"),  # string, strict model
    ],
)
def test_invalid_shapes_are_422(api: TestClient, body: dict[str, Any]) -> None:
    assert api.post("/vendor/offers", json=body, headers=H()).status_code == 422


def test_per_customer_limit_round_trips_and_can_be_cleared(api: TestClient) -> None:
    created = api.post("/vendor/offers", json=bundle_body(per_customer_limit=2), headers=H())
    assert created.status_code == 201, created.text
    offer = created.json()
    assert offer["per_customer_limit"] == 2
    cleared = api.patch(
        f"/vendor/offers/{offer['id']}", json=bundle_body(per_customer_limit=None), headers=H()
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["per_customer_limit"] is None


def test_service_trigger_gift_offer_is_allowed_but_not_cart_applicable(api: TestClient) -> None:
    body = {
        "offer_type": "free_gift",
        "title": "Facial + free lotion",
        "gift_stock_total": 10,
        "items": [
            {"role": "trigger", "item_kind": "service", "ref_id": SERVICE_A},
            {"role": "reward", "item_kind": "product", "ref_id": LA2},
        ],
    }
    res = api.post("/vendor/offers", json=body, headers=H())
    assert res.status_code == 201, res.text
    assert res.json()["cart_applicable"] is False


def service_bundle_body(**over: Any) -> dict[str, Any]:
    body = bundle_body(
        title="Frame + shoot",
        bundle_pricing="fixed_price",
        addon_percent_off=None,
        bundle_price_ngwee=20_000,
        items=[
            {"role": "anchor", "item_kind": "product", "ref_id": LA1},
            {"role": "addon", "item_kind": "service", "ref_id": SERVICE_BOOKABLE},
        ],
    )
    body.update(over)
    return body


def test_bundle_with_a_bookable_service_is_cart_applicable(api: TestClient) -> None:
    res = api.post("/vendor/offers", json=service_bundle_body(), headers=H())
    assert res.status_code == 201, res.text
    assert res.json()["cart_applicable"] is True


def test_bundle_service_must_be_bookable_at_a_fixed_price(api: TestClient) -> None:
    items = [
        {"role": "anchor", "item_kind": "product", "ref_id": LA1},
        {"role": "addon", "item_kind": "service", "ref_id": SERVICE_A},  # not bookable
    ]
    res = api.post("/vendor/offers", json=service_bundle_body(items=items), headers=H())
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "offers.service_not_bookable"


def test_bundle_allows_only_one_service_booked_once(api: TestClient) -> None:
    two = [
        {"role": "anchor", "item_kind": "service", "ref_id": SERVICE_BOOKABLE},
        {"role": "addon", "item_kind": "service", "ref_id": SERVICE_A},
    ]
    assert (
        api.post("/vendor/offers", json=service_bundle_body(items=two), headers=H()).status_code
        == 422
    )
    twice = [
        {"role": "anchor", "item_kind": "product", "ref_id": LA1},
        {"role": "addon", "item_kind": "service", "ref_id": SERVICE_BOOKABLE, "qty": 2},
    ]
    assert (
        api.post("/vendor/offers", json=service_bundle_body(items=twice), headers=H()).status_code
        == 422
    )


def test_preview_prices_the_service_line_with_the_rest_of_the_set(api: TestClient) -> None:
    # Product 10_000 + service booking price 20_000 = 30_000 list; bundle price 21_000.
    res = api.post(
        "/vendor/offers/preview",
        json=service_bundle_body(bundle_price_ngwee=21_000),
        headers=H(),
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["applies"] is True
    assert body["list_total_ngwee"] == 30_000
    assert body["pay_ngwee"] == 21_000
    kinds = {line["ref_id"]: line for line in body["lines"]}
    assert kinds[SERVICE_BOOKABLE]["list_total_ngwee"] == 20_000
    assert sum(line["final_total_ngwee"] for line in body["lines"]) == 21_000


def test_gift_stock_cannot_drop_below_reserved(api: TestClient, fake: FakeClient) -> None:
    body = {
        "offer_type": "free_gift",
        "title": "Free brush",
        "gift_stock_total": 10,
        "items": [
            {"role": "trigger", "item_kind": "product", "ref_id": LA1},
            {"role": "reward", "item_kind": "product", "ref_id": LA2},
        ],
    }
    offer_id = api.post("/vendor/offers", json=body, headers=H()).json()["id"]
    next(r for r in fake.table("offers").rows if r["id"] == offer_id)["gift_stock_reserved"] = 4
    res = api.patch(f"/vendor/offers/{offer_id}", json={**body, "gift_stock_total": 3}, headers=H())
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "offers.gift_stock_below_reserved"


def test_type_is_immutable(api: TestClient) -> None:
    offer_id = api.post("/vendor/offers", json=bundle_body(), headers=H()).json()["id"]
    body = {
        "offer_type": "buy_n_pay_m",
        "title": "x",
        "buy_n": 3,
        "pay_m": 2,
        "items": [{"role": "eligible", "item_kind": "product", "ref_id": LA1}],
    }
    res = api.patch(f"/vendor/offers/{offer_id}", json=body, headers=H())
    assert res.status_code == 422


def test_rate_limited(api: TestClient, rate_calls: list[str]) -> None:
    rate_calls.extend(["x"] * 100)
    res = api.post("/vendor/offers", json=bundle_body(), headers=H())
    assert res.status_code == 429


def test_flag_off_hides_vendor_offers(api: TestClient, fake: FakeClient) -> None:
    fake.table("feature_flags").rows[0]["enabled"] = False
    assert api.get("/vendor/offers", headers=H()).status_code == 404
    assert api.post("/vendor/offers", json=bundle_body(), headers=H()).status_code == 404


def test_archive_soft_deletes(api: TestClient) -> None:
    offer_id = api.post("/vendor/offers", json=bundle_body(), headers=H()).json()["id"]
    assert api.delete(f"/vendor/offers/{offer_id}", headers=H()).json()["status"] == "archived"
    assert api.get("/vendor/offers", headers=H()).json()["items"] == []


def test_public_badges_and_pdp_bundle(api: TestClient, fake: FakeClient) -> None:
    offer_id = api.post(
        "/vendor/offers",
        json=bundle_body(starts_at="2026-01-01T00:00:00+00:00"),
        headers=H(),
    ).json()["id"]
    badges = api.get(f"/offers/badges?listing_ids={LA1},{LA2},{LB1}").json()["badges"]
    assert set(badges) == {LA1, LA2}
    assert badges[LA1]["offer_type"] == "bundle"
    assert badges[LA1]["addon_percent_off"] == 75
    pdp = api.get(f"/offers/listing/{LA1}").json()["offers"]
    assert [o["id"] for o in pdp] == [offer_id]
    assert pdp[0]["list_total_ngwee"] == 12_000
    assert pdp[0]["pay_ngwee"] == 10_500
    fake.table("feature_flags").rows[0]["enabled"] = False
    assert api.get(f"/offers/badges?listing_ids={LA1}").json()["badges"] == {}
    assert api.get(f"/offers/listing/{LA1}").json()["offers"] == []


def test_public_hides_gift_offer_when_pool_is_empty(api: TestClient, fake: FakeClient) -> None:
    body = {
        "offer_type": "free_gift",
        "title": "Free brush",
        "status": "active",
        "starts_at": "2026-01-01T00:00:00+00:00",
        "gift_stock_total": 2,
        "items": [
            {"role": "trigger", "item_kind": "product", "ref_id": LA1},
            {"role": "reward", "item_kind": "product", "ref_id": LA2},
        ],
    }
    offer_id = api.post("/vendor/offers", json=body, headers=H()).json()["id"]
    assert LA1 in api.get(f"/offers/badges?listing_ids={LA1}").json()["badges"]
    next(r for r in fake.table("offers").rows if r["id"] == offer_id)["gift_stock_reserved"] = 2
    assert api.get(f"/offers/badges?listing_ids={LA1}").json()["badges"] == {}


def test_admin_pause_overrides_vendor(
    api: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    offer_id = api.post(
        "/vendor/offers", json=bundle_body(starts_at="2026-01-01T00:00:00+00:00"), headers=H()
    ).json()["id"]
    # Vendor role cannot reach the admin route.
    assert api.post(f"/admin/offers/{offer_id}/pause", json={}, headers=H()).status_code == 403
    monkeypatch.setattr(
        "app.core.auth._load_user_roles", lambda uid, service_client: frozenset({"admin"})
    )
    res = api.post(f"/admin/offers/{offer_id}/pause", json={"note": "abuse"}, headers=H("b"))
    assert res.status_code == 200, res.text
    assert res.json()["paused_by_admin"] is True
    assert res.json()["live"] is False
    audit = [r for r in fake.table("audit_log").rows if r.get("action") == "offer.admin_pause"]
    assert len(audit) == 1
    assert api.get(f"/offers/badges?listing_ids={LA1}").json()["badges"] == {}


def _as_roles(monkeypatch: pytest.MonkeyPatch, *roles: str) -> None:
    monkeypatch.setattr(
        "app.core.auth._load_user_roles", lambda uid, service_client: frozenset(roles)
    )


def test_admin_offer_list_filters_and_vendor_names(
    api: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = api.post("/vendor/offers", json=bundle_body(title="Live kit"), headers=H()).json()
    draft = api.post(
        "/vendor/offers", json=bundle_body(title="Draft kit", status="draft"), headers=H()
    ).json()
    theirs = api.post(
        "/vendor/offers",
        json={
            "offer_type": "buy_n_pay_m",
            "title": "3 for 2",
            "status": "active",
            "buy_n": 3,
            "pay_m": 2,
            "items": [{"role": "eligible", "item_kind": "product", "ref_id": LB1}],
        },
        headers=H("b"),
    ).json()
    # A vendor cannot list across vendors through the admin route.
    assert api.get("/admin/offers", headers=H()).status_code == 403
    _as_roles(monkeypatch, "admin")
    every = api.get("/admin/offers", headers=H()).json()
    assert {o["id"] for o in every["items"]} == {live["id"], draft["id"], theirs["id"]}
    assert every["truncated"] is False
    by_id = {o["id"]: o for o in every["items"]}
    assert by_id[theirs["id"]]["vendor_name"] == "Shop B"
    assert by_id[live["id"]]["vendor_name"] == "Shop A"

    def ids(query: str) -> set[str]:
        res = api.get(f"/admin/offers?{query}", headers=H())
        assert res.status_code == 200, res.text
        return {o["id"] for o in res.json()["items"]}

    assert ids("status=draft") == {draft["id"]}
    assert ids("offer_type=buy_n_pay_m") == {theirs["id"]}
    assert ids(f"vendor_id={VENDOR_B}") == {theirs["id"]}
    assert ids("q=KIT") == {live["id"], draft["id"]}
    assert ids("state=live") == {live["id"], theirs["id"]}
    api.post(f"/admin/offers/{theirs['id']}/pause", json={"note": "abuse"}, headers=H())
    assert ids("state=admin_paused") == {theirs["id"]}
    assert ids("state=live") == {live["id"]}
    # Unknown filter values are validation errors, not silent "all".
    assert api.get("/admin/offers?status=bogus", headers=H()).status_code == 422
    assert api.get("/admin/offers?state=bogus", headers=H()).status_code == 422


def test_admin_unpause_is_audited_and_restores_live(
    api: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    offer_id = api.post(
        "/vendor/offers", json=bundle_body(starts_at="2026-01-01T00:00:00+00:00"), headers=H()
    ).json()["id"]
    _as_roles(monkeypatch, "admin")
    paused = api.post(f"/admin/offers/{offer_id}/pause", json={"note": "check"}, headers=H())
    assert paused.json()["admin_note"] == "check"
    res = api.post(f"/admin/offers/{offer_id}/unpause", json={}, headers=H())
    assert res.status_code == 200, res.text
    assert res.json()["paused_by_admin"] is False
    assert res.json()["live"] is True
    actions = [
        r.get("action")
        for r in fake.table("audit_log").rows
        if r.get("entity_id") == offer_id and str(r.get("action")).startswith("offer.admin")
    ]
    assert actions == ["offer.admin_pause", "offer.admin_unpause"]
    unpause = next(
        r for r in fake.table("audit_log").rows if r.get("action") == "offer.admin_unpause"
    )
    assert unpause["before"]["paused_by_admin"] is True
    assert unpause["after"]["paused_by_admin"] is False


def test_admin_offer_routes_follow_the_permission_map(
    api: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    offer_id = api.post("/vendor/offers", json=bundle_body(), headers=H()).json()["id"]
    fake.table("admin_roles").rows.extend(
        [
            {"key": "rbac_ads", "permissions": ["ads.manage"]},
            {"key": "rbac_finance", "permissions": ["finance.read"]},
        ]
    )
    wrapper = MagicMock()
    wrapper.client = fake
    monkeypatch.setattr("app.core.auth.get_supabase_service_client", lambda: wrapper)
    # A custom role without ads.manage is refused on every admin offers route.
    _as_roles(monkeypatch, "rbac_finance")
    assert api.get("/admin/offers", headers=H()).status_code == 403
    assert api.post(f"/admin/offers/{offer_id}/pause", json={}, headers=H()).status_code == 403
    assert api.post(f"/admin/offers/{offer_id}/unpause", json={}, headers=H()).status_code == 403
    # Customers and moderators (no ads.manage) are refused too.
    for roles in (("customer",), ("moderator",)):
        _as_roles(monkeypatch, *roles)
        assert api.get("/admin/offers", headers=H()).status_code == 403
    # A custom role granted ads.manage may list and pause.
    _as_roles(monkeypatch, "rbac_ads")
    assert api.get("/admin/offers", headers=H()).status_code == 200
    res = api.post(f"/admin/offers/{offer_id}/pause", json={}, headers=H())
    assert res.status_code == 200, res.text
    assert not [r for r in fake.table("audit_log").rows if r.get("action") == "offer.admin_unpause"]
    assert api.post("/admin/offers/not-a-uuid/pause", json={}, headers=H()).status_code == 404


def test_card_surfaces_share_server_side_badges(
    api: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Home feed, stream, search and storefront read the same fail-closed badges."""
    from app.routers.home_feed import _attach_offer_badges as attach_feed
    from app.routers.search import _attach_offer_badges as attach_search
    from app.services.offers import badges as badges_mod
    from app.services.search import SearchHit, SearchResponse

    offer_id = api.post(
        "/vendor/offers", json=bundle_body(starts_at="2026-01-01T00:00:00+00:00"), headers=H()
    ).json()["id"]
    for row in fake.table("vendor_listings").rows:
        row["product_id"] = {LA1: "c1000000-0000-4000-8000-00000000000c"}.get(row["id"])

    # Listing cards (home feed sections + stream): anchor and add-on are badged.
    listings = [MagicMock(id=LA1, offer_badge=None), MagicMock(id=LB1, offer_badge=None)]
    attach_feed(fake, listings)
    assert listings[0].offer_badge.offer_id == offer_id
    assert listings[0].offer_badge.addon_percent_off == 75
    assert listings[1].offer_badge is None

    # Storefront: only that vendor's live offers.
    assert set(badges_mod.vendor_listing_badges(fake, VENDOR_A)) == {LA1, LA2}
    assert badges_mod.vendor_listing_badges(fake, VENDOR_B) == {}

    # Search: a product hit is badged through its active listing; a listing hit directly.
    def hit(kind: str, entity_id: str) -> SearchHit:
        return SearchHit(
            id=f"{kind}:{entity_id}",
            entity_kind=kind,
            entity_id=entity_id,
            title="x",
            rrf_score=1.0,
        )

    response = SearchResponse(
        query="kit",
        expanded_query="kit",
        page=1,
        page_size=20,
        total=3,
        results=[
            hit("product", "c1000000-0000-4000-8000-00000000000c"),
            hit("listing", LA2),
            hit("vendor", VENDOR_A),
        ],
        degraded=False,
    )
    attach_search(fake, response)
    assert [h.offer_badge.offer_id if h.offer_badge else None for h in response.results] == [
        offer_id,
        offer_id,
        None,
    ]

    # Admin pause removes the badge on every surface.
    next(r for r in fake.table("offers").rows if r["id"] == offer_id)["paused_by_admin"] = True
    assert badges_mod.listing_badges(fake, [LA1]) == {}
    assert badges_mod.vendor_listing_badges(fake, VENDOR_A) == {}


def test_card_badges_fail_closed(fake: FakeClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.offers import badges as badges_mod

    fake.table("feature_flags").rows[0]["enabled"] = False
    assert badges_mod.listing_badges(fake, [LA1]) == {}
    assert badges_mod.product_badges(fake, ["c1000000-0000-4000-8000-00000000000c"]) == {}
    fake.table("feature_flags").rows[0]["enabled"] = True

    def boom(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("db down")

    monkeypatch.setattr(badges_mod, "load_live_offer_rows", boom)
    fake.table("offer_items").rows.append({"offer_id": "x", "listing_id": LA1})
    assert badges_mod.listing_badges(fake, [LA1]) == {}
    assert badges_mod.vendor_listing_badges(fake, VENDOR_A) == {}


# --- paid service bookings keep the bundle alive -------------------------------------


def _with_open_booking(monkeypatch: pytest.MonkeyPatch, open_: bool) -> None:
    rows = [{"order_item_id": "i-1", "order_id": "o-1", "order_status": "placed", "paid": True}]
    monkeypatch.setattr(FakeClient, "open_bookings", rows if open_ else [])


def test_archive_is_allowed_while_a_paid_service_booking_is_open(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """King's rule: an offer can end with open bookings (booked customers keep the price)."""
    offer_id = api.post("/vendor/offers", json=bundle_body(), headers=H()).json()["id"]
    _with_open_booking(monkeypatch, True)
    res = api.delete(f"/vendor/offers/{offer_id}", headers=H())
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "archived"


def test_reprice_blocked_but_pause_allowed_while_a_paid_service_booking_is_open(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    offer_id = api.post("/vendor/offers", json=bundle_body(), headers=H()).json()["id"]
    _with_open_booking(monkeypatch, True)
    reprice = api.patch(
        f"/vendor/offers/{offer_id}", json=bundle_body(addon_percent_off=50), headers=H()
    )
    assert reprice.status_code == 409
    assert reprice.json()["error"]["code"] == "offers.open_service_bookings"
    items = [
        {"role": "anchor", "item_kind": "product", "ref_id": LA1},
        {"role": "addon", "item_kind": "product", "ref_id": LA2, "qty": 2},
    ]
    assert (
        api.patch(
            f"/vendor/offers/{offer_id}", json=bundle_body(items=items), headers=H()
        ).status_code
        == 409
    )
    same = api.patch(f"/vendor/offers/{offer_id}", json=bundle_body(title="Renamed"), headers=H())
    assert same.status_code == 200, same.text
    paused = api.patch(f"/vendor/offers/{offer_id}", json=bundle_body(status="paused"), headers=H())
    assert paused.status_code == 200, paused.text
    assert paused.json()["status"] == "paused"
    # Back to draft would drop the booked customer's price (draft is not honoured): refused.
    _with_open_booking(monkeypatch, True)
    draft = api.patch(f"/vendor/offers/{offer_id}", json=bundle_body(status="draft"), headers=H())
    assert draft.status_code == 409
    assert draft.json()["error"]["code"] == "offers.open_service_bookings"


def test_ending_the_window_is_allowed_while_a_paid_service_booking_is_open(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    offer_id = api.post("/vendor/offers", json=bundle_body(), headers=H()).json()["id"]
    _with_open_booking(monkeypatch, True)
    ended = api.patch(
        f"/vendor/offers/{offer_id}",
        json=bundle_body(ends_at="2026-12-06T00:00:00Z"),
        headers=H(),
    )
    assert ended.status_code == 200, ended.text


def test_open_service_bookings_come_from_the_sql_function() -> None:
    from app.services.offers.service_bookings import open_paid_service_bookings

    client = MagicMock()
    client.rpc.return_value.execute.return_value = MagicMock(
        data=[
            {"order_item_id": "i-paid", "order_id": "ord-1", "order_status": "placed",
             "paid": True},
            {"order_item_id": "i-unpaid", "order_id": "ord-2", "order_status": "placed",
             "paid": False},
            {"order_item_id": None},
        ]  # fmt: skip
    )
    found = open_paid_service_bookings(client, offer_id="o-1")
    client.rpc.assert_called_once_with("offer_open_service_bookings", {"p_offer_id": "o-1"})
    assert [(b.order_item_id, b.paid) for b in found] == [("i-paid", True), ("i-unpaid", False)]
    # No table read: PostgREST's row cap cannot hide a booking any more.
    client.table.assert_not_called()


def test_vendor_write_rechecks_under_the_lock_when_a_booking_lands_late(
    api: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The pre-check saw no booking; one is placed before the write: the RPC refuses."""
    offer_id = api.post("/vendor/offers", json=bundle_body(), headers=H()).json()["id"]
    _with_open_booking(monkeypatch, True)
    res = api.patch(
        f"/vendor/offers/{offer_id}", json=bundle_body(addon_percent_off=50), headers=H()
    )
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "offers.open_service_bookings"
    row = next(r for r in fake.table("offers").rows if r["id"] == offer_id)
    assert row["addon_percent_off"] == 75
    name, params = fake.rpc_calls[-1]
    assert name == "offer_guarded_write"
    assert params["p_enforce"] is True
    assert params["p_vendor_id"] == VENDOR_A


def test_vendor_title_edit_does_not_enforce_but_still_goes_through_the_lock(
    api: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    offer_id = api.post("/vendor/offers", json=bundle_body(), headers=H()).json()["id"]
    _with_open_booking(monkeypatch, True)
    res = api.patch(f"/vendor/offers/{offer_id}", json=bundle_body(title="Renamed"), headers=H())
    assert res.status_code == 200, res.text
    assert fake.rpc_calls[-1][1]["p_enforce"] is False
    assert fake.rpc_calls[-1][1]["p_items"]  # item set replaced in the same call


def test_offer_terms_changed_detects_price_and_items_not_the_window() -> None:
    from datetime import UTC, datetime

    from app.routers.vendor_offers import _item_rows, _offer_terms_changed

    body = OfferWriteRequest.model_validate(bundle_body())
    starts = datetime(2026, 1, 1, tzinfo=UTC)
    base = {
        "bundle_pricing": body.bundle_pricing,
        "addon_percent_off": body.addon_percent_off,
        "bundle_price_ngwee": body.bundle_price_ngwee,
        "per_customer_limit": body.per_customer_limit,
        "max_applications_per_order": body.max_applications_per_order,
        "ends_at": None,
        "starts_at": starts.isoformat(),
    }
    body = body.model_copy(update={"ends_at": None, "starts_at": starts})
    items = _item_rows("o-1", body)
    assert _offer_terms_changed("o-1", base, items, body) is False
    assert _offer_terms_changed(
        "o-1", {**base, "addon_percent_off": (body.addon_percent_off or 0) + 5}, items, body
    )
    assert _offer_terms_changed("o-1", {**base, "per_customer_limit": 3}, items, body)
    assert _offer_terms_changed("o-1", {**base, "max_applications_per_order": 9}, items, body)
    # Ending / moving the window is allowed with open bookings: not a term.
    assert not _offer_terms_changed(
        "o-1", {**base, "ends_at": "2026-02-01T00:00:00+00:00"}, items, body
    )
    assert not _offer_terms_changed(
        "o-1", {**base, "starts_at": "2025-12-01T00:00:00+00:00"}, items, body
    )
    assert _offer_terms_changed("o-1", base, items[:-1], body)
    # Only the title / per-customer limit changed: not a terms change.
    assert _offer_terms_changed("o-1", base, list(reversed(items)), body) is False


def test_admin_pause_blocked_while_a_paid_service_booking_is_open(
    api: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    offer_id = api.post(
        "/vendor/offers", json=bundle_body(starts_at="2026-01-01T00:00:00+00:00"), headers=H()
    ).json()["id"]
    _as_roles(monkeypatch, "admin")
    _with_open_booking(monkeypatch, True)
    res = api.post(f"/admin/offers/{offer_id}/pause", json={"note": "check"}, headers=H())
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "offers.open_service_bookings"
    assert next(r for r in fake.table("offers").rows if r["id"] == offer_id).get(
        "paused_by_admin"
    ) in (None, False)
    # Unpausing is never blocked, and a pause with no open booking still works.
    _with_open_booking(monkeypatch, False)
    assert api.post(f"/admin/offers/{offer_id}/pause", json={}, headers=H()).status_code == 200
    _with_open_booking(monkeypatch, True)
    assert api.post(f"/admin/offers/{offer_id}/unpause", json={}, headers=H()).status_code == 200


def test_admin_force_pause_needs_a_reason_and_is_audited(
    api: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    offer_id = api.post(
        "/vendor/offers", json=bundle_body(starts_at="2026-01-01T00:00:00+00:00"), headers=H()
    ).json()["id"]
    _as_roles(monkeypatch, "admin")
    _with_open_booking(monkeypatch, True)
    no_reason = api.post(f"/admin/offers/{offer_id}/pause", json={"force": True}, headers=H())
    assert no_reason.status_code == 400
    assert no_reason.json()["error"]["code"] == "offers.override_reason_required"
    forced = api.post(
        f"/admin/offers/{offer_id}/pause",
        json={"force": True, "reason": "Reported as fraud"},
        headers=H(),
    )
    assert forced.status_code == 200, forced.text
    assert next(r for r in fake.table("offers").rows if r["id"] == offer_id)["paused_by_admin"]
    audit = [r for r in fake.table("audit_log").rows if r.get("entity_id") == offer_id]
    assert audit[-1]["action"] == "offer.admin_pause_override"
    assert "Reported as fraud" in str(audit[-1])


def test_vendor_cannot_force_past_the_guard(api: TestClient) -> None:
    offer_id = api.post("/vendor/offers", json=bundle_body(), headers=H()).json()["id"]
    res = api.post(
        f"/admin/offers/{offer_id}/pause", json={"force": True, "reason": "x"}, headers=H()
    )
    assert res.status_code in (401, 403)


def test_admin_force_pause_with_no_booking_is_a_plain_audited_pause(
    api: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    offer_id = api.post(
        "/vendor/offers", json=bundle_body(starts_at="2026-01-01T00:00:00+00:00"), headers=H()
    ).json()["id"]
    _as_roles(monkeypatch, "admin")
    _with_open_booking(monkeypatch, False)
    res = api.post(
        f"/admin/offers/{offer_id}/pause", json={"force": True, "reason": "just in case"},
        headers=H(),
    )
    assert res.status_code == 200, res.text
    audit = [r for r in fake.table("audit_log").rows if r.get("entity_id") == offer_id]
    assert audit[-1]["action"] == "offer.admin_pause"
    assert "override_reason" not in str(audit[-1])
    assert fake.rpc_calls[-1][1]["p_enforce"] is False


def test_admin_force_on_a_non_bundle_needs_no_override(
    api: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    offer_id = api.post(
        "/vendor/offers", json=bxgy_body(starts_at="2026-01-01T00:00:00+00:00"), headers=H()
    ).json()["id"]
    _as_roles(monkeypatch, "admin")
    _with_open_booking(monkeypatch, True)  # would block a bundle; irrelevant to a bxgy
    res = api.post(f"/admin/offers/{offer_id}/pause", json={"force": True}, headers=H())
    assert res.status_code == 200, res.text
    audit = [r for r in fake.table("audit_log").rows if r.get("entity_id") == offer_id]
    assert audit[-1]["action"] == "offer.admin_pause"


def test_guarded_write_maps_database_errors() -> None:
    from app.errors import AppError
    from app.services.offers.service_bookings import guarded_offer_write

    client = MagicMock()
    client.rpc.return_value.execute.side_effect = RuntimeError("OFFER_NOT_FOUND")
    with pytest.raises(AppError) as missing:
        guarded_offer_write(client, offer_id="o", vendor_id="v", patch={}, enforce=True)
    assert missing.value.http_status == 404
    client.rpc.return_value.execute.side_effect = RuntimeError("OFFER_GIFT_STOCK_BELOW_RESERVED")
    with pytest.raises(AppError) as stock:
        guarded_offer_write(client, offer_id="o", vendor_id="v", patch={}, enforce=True)
    assert stock.value.http_status == 422
    assert stock.value.code == "offers.gift_stock_below_reserved"
    client.rpc.return_value.execute.side_effect = RuntimeError("boom")
    with pytest.raises(RuntimeError):
        guarded_offer_write(client, offer_id="o", vendor_id="v", patch={}, enforce=True)
    client.rpc.return_value.execute.side_effect = None
    client.rpc.return_value.execute.return_value = MagicMock(data=3)
    assert guarded_offer_write(client, offer_id="o", vendor_id=None, patch={}, enforce=False) == 3
