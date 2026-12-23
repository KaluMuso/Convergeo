"""Vendor bulk price edit: rules, guards, atomicity, idempotency and app startup."""

from __future__ import annotations

import copy
from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from app.core import ratelimit_policies
from app.deps import get_supabase_client
from app.main import create_app
from app.routers import vendor_bulk_price, vendor_listings_manage
from app.services.listings import bulk_price, price_guards
from app.services.listings.bulk_price import (
    SKIP_COMPARE_AT,
    SKIP_INVALID_PRICE,
    SKIP_NOT_EDITABLE,
    SKIP_NOT_FIXED_PRICE,
    SKIP_NOT_FOUND,
    SKIP_PROHIBITED,
    SKIP_REMOVED,
    SKIP_TIER_PRICING,
    build_bulk_price_rows,
    compute_new_price_ngwee,
)
from fastapi.testclient import TestClient

USER_A = "11111111-1111-1111-1111-111111111111"
USER_B = "22222222-2222-2222-2222-222222222222"
VENDOR_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
VENDOR_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
L1 = "a1a1a1a1-a1a1-a1a1-a1a1-a1a1a1a1a1a1"
L2 = "a2a2a2a2-a2a2-a2a2-a2a2-a2a2a2a2a2a2"
L_TIER = "a3a3a3a3-a3a3-a3a3-a3a3-a3a3a3a3a3a3"
L_CMP = "a4a4a4a4-a4a4-a4a4-a4a4-a4a4a4a4a4a4"
L_REMOVED = "a5a5a5a5-a5a5-a5a5-a5a5-a5a5a5a5a5a5"
L_RANGE = "a6a6a6a6-a6a6-a6a6-a6a6-a6a6a6a6a6a6"
L_FOREIGN = "b1b1b1b1-b1b1-b1b1-b1b1-b1b1b1b1b1b1"
OP = "0f0f0f0f-0f0f-4f0f-8f0f-0f0f0f0f0f0f"
H = {"Authorization": "Bearer t"}


# --------------------------------------------------------------------------- fakes
class RpcError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(f"{code}: bulk price failure")
        self.code = code


class Query:
    def __init__(self, fake: FakeClient, name: str) -> None:
        self.fake = fake
        self.name = name
        self.filters: list[tuple[str, str, Any]] = []
        self.op = "select"
        self.payload: Any = None
        self.single = False

    def select(self, _cols: str, **_k: Any) -> Query:
        return self

    def eq(self, col: str, val: Any) -> Query:
        self.filters.append(("eq", col, val))
        return self

    def in_(self, col: str, vals: list[Any]) -> Query:
        self.fake.in_sizes.append(len(vals))
        self.filters.append(("in", col, vals))
        return self

    def order(self, *_a: Any, **_k: Any) -> Query:
        return self

    def maybe_single(self) -> Query:
        self.single = True
        return self

    def update(self, payload: dict[str, Any]) -> Query:
        self.op, self.payload = "update", payload
        return self

    def insert(self, payload: Any) -> Query:
        self.op, self.payload = "insert", payload
        return self

    def _match(self, row: dict[str, Any]) -> bool:
        for kind, col, val in self.filters:
            if "." in col:
                continue
            if kind == "eq" and row.get(col) != val:
                return False
            if kind == "in" and row.get(col) not in val:
                return False
        return True

    def execute(self) -> MagicMock:
        if self.op != "select":
            self.fake.direct_writes.append((self.name, self.op))
        rows = [copy.deepcopy(r) for r in self.fake.tables[self.name] if self._match(r)]
        if self.single:
            return MagicMock(data=rows[0] if rows else None)
        return MagicMock(data=rows)


class FakeClient:
    """In-memory Supabase stand-in whose ``rpc`` mimics apply_vendor_bulk_price's contract."""

    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {
            "vendors": [
                {"id": VENDOR_A, "owner_user_id": USER_A, "status": "active"},
                {"id": VENDOR_B, "owner_user_id": USER_B, "status": "active"},
            ],
            "vendor_listings": [
                self.listing(L1, VENDOR_A, 10_000, "Alpha cable"),
                self.listing(L2, VENDOR_A, 20_000, "Beta charger"),
                self.listing(
                    L_TIER,
                    VENDOR_A,
                    25_000,
                    "Wholesale widget",
                    price_tiers=[{"min_qty": 10, "price_ngwee": 20_000}],
                ),
                self.listing(L_CMP, VENDOR_A, 5_000, "On sale item", compare_at_ngwee=5_500),
                self.listing(L_REMOVED, VENDOR_A, 7_000, "Old stock", status="removed"),
                self.listing(L_RANGE, VENDOR_A, 8_000, "Range priced", pricing_mode="range"),
                self.listing(L_FOREIGN, VENDOR_B, 30_000, "Other vendor item"),
            ],
            "cart_items": [],
            "vendor_price_change_batches": [],
            "vendor_price_change_batch_items": [],
        }
        self.direct_writes: list[tuple[str, str]] = []
        self.rpc_calls: list[dict[str, Any]] = []
        self.lock_order: list[str] = []
        self.in_sizes: list[int] = []
        self.fail_rpc_on_row: int | None = None
        self.rpc_error_code: str = "BP001"

    @staticmethod
    def listing(lid: str, vendor: str, price: int, title: str, **extra: Any) -> dict[str, Any]:
        return {
            "id": lid,
            "vendor_id": vendor,
            "status": "active",
            "price_ngwee": price,
            "compare_at_ngwee": None,
            "price_tiers": None,
            "pricing_mode": "fixed",
            "title_override": title,
            "products": None,
            **extra,
        }

    def table(self, name: str) -> Query:
        return Query(self, name)

    def price(self, lid: str) -> int:
        return int(next(r["price_ngwee"] for r in self.tables["vendor_listings"] if r["id"] == lid))

    def rpc(self, name: str, params: dict[str, Any]) -> Any:
        assert name == "apply_vendor_bulk_price"
        fake = self
        self.rpc_calls.append(params)

        class Call:
            def execute(self) -> MagicMock:
                return MagicMock(data=fake._apply(params))

        return Call()

    def _apply(self, p: dict[str, Any]) -> dict[str, Any]:
        batches = self.tables["vendor_price_change_batches"]
        items = self.tables["vendor_price_change_batch_items"]
        found = next(
            (
                b
                for b in batches
                if b["vendor_id"] == p["p_vendor_id"] and b["operation_id"] == p["p_operation_id"]
            ),
            None,
        )
        if found is not None:
            if found["request_hash"] != p["p_request_hash"]:
                raise RpcError("BP003")
            return self._result(found, items, replay=True)
        snapshot = copy.deepcopy(self.tables)  # one "transaction"
        try:
            batch = {
                "id": str(uuid4()),
                "vendor_id": p["p_vendor_id"],
                "actor_user_id": p["p_actor_user_id"],
                "operation_id": p["p_operation_id"],
                "request_hash": p["p_request_hash"],
                "adjustment_kind": p["p_adjustment_kind"],
                "adjustment_value": p["p_adjustment_value"],
                "listing_count": len(p["p_items"]),
                "applied_count": 0,
            }
            batches.append(batch)
            for index, item in enumerate(sorted(p["p_items"], key=lambda i: i["listing_id"])):
                self.lock_order.append(item["listing_id"])
                row = next(
                    (
                        r
                        for r in self.tables["vendor_listings"]
                        if r["id"] == item["listing_id"] and r["vendor_id"] == p["p_vendor_id"]
                    ),
                    None,
                )
                if row is None:
                    raise RpcError("BP002")
                if (
                    row["status"] not in ("draft", "active", "paused")
                    or row.get("price_tiers")
                    or row.get("pricing_mode", "fixed") != "fixed"
                    or (
                        row.get("compare_at_ngwee") is not None
                        and row["compare_at_ngwee"] <= item["new_price_ngwee"]
                    )
                ):
                    raise RpcError("BP005")
                if row["price_ngwee"] != item["old_price_ngwee"] or self.fail_rpc_on_row == index:
                    raise RpcError(self.rpc_error_code)
                row["price_ngwee"] = item["new_price_ngwee"]
                items.append(
                    {
                        "batch_id": batch["id"],
                        "vendor_id": p["p_vendor_id"],
                        "actor_user_id": p["p_actor_user_id"],
                        **{
                            k: item[k]
                            for k in (
                                "listing_id",
                                "title",
                                "old_price_ngwee",
                                "new_price_ngwee",
                                "warnings",
                            )
                        },
                    }
                )
            batch["applied_count"] = len(p["p_items"])
        except Exception:
            self.tables = snapshot  # rollback: nothing from the batch survives
            raise
        return self._result(batch, items, replay=False)

    @staticmethod
    def _result(
        batch: dict[str, Any], items: list[dict[str, Any]], *, replay: bool
    ) -> dict[str, Any]:
        return {
            "batch_id": batch["id"],
            "replay": replay,
            "applied_count": batch["applied_count"],
            "lines": [i for i in items if i["batch_id"] == batch["id"]],
        }


@pytest.fixture
def fake() -> FakeClient:
    return FakeClient()


def _make_client(
    monkeypatch: pytest.MonkeyPatch, fake: FakeClient, user: str, roles: frozenset[str]
) -> Generator[TestClient, None, None]:
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": user, "exp": 9_999_999_999},
    )
    monkeypatch.setattr("app.core.auth._load_user_roles", lambda uid, sc: roles)
    wrapper = MagicMock()
    wrapper.client = fake
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: wrapper)
    monkeypatch.setattr("app.supabase_client.get_supabase_service_client", lambda: wrapper)
    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: wrapper
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def vendor_a(
    monkeypatch: pytest.MonkeyPatch, fake: FakeClient
) -> Generator[TestClient, None, None]:
    yield from _make_client(monkeypatch, fake, USER_A, frozenset({"vendor"}))


@pytest.fixture
def customer(
    monkeypatch: pytest.MonkeyPatch, fake: FakeClient
) -> Generator[TestClient, None, None]:
    yield from _make_client(monkeypatch, fake, USER_A, frozenset({"customer"}))


def _body(
    ids: list[str], value: int = 500, kind: str = "delta_ngwee", op: str | None = OP
) -> dict[str, Any]:
    body: dict[str, Any] = {"listing_ids": ids, "adjustment_kind": kind, "adjustment_value": value}
    if op is not None:
        body["operation_id"] = op
    return body


APPLY = "/vendor/listings/bulk-price/apply"
PREVIEW = "/vendor/listings/bulk-price/preview"


# ------------------------------------------------------------------ startup / registry
def test_create_app_boots_with_both_routes_in_the_rate_limit_registry() -> None:
    app = create_app()  # asserts every mutating route has a policy; raises otherwise
    paths = app.openapi()["paths"]
    for route in ("/vendor/listings/bulk-price/preview", "/vendor/listings/bulk-price/apply"):
        assert "post" in paths[route]
        assert f"POST {route}" in ratelimit_policies.POLICIES


def test_missing_policy_would_stop_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    policies = dict(ratelimit_policies.POLICIES)
    policies.pop("POST /vendor/listings/bulk-price/apply")
    monkeypatch.setattr(ratelimit_policies, "POLICIES", policies)
    with pytest.raises(Exception, match="bulk-price/apply"):
        create_app()


# ------------------------------------------------------------------------ pure rules
def test_compute_percent_adjustment_in_ngwee() -> None:
    assert (
        compute_new_price_ngwee(
            old_price_ngwee=10_000, adjustment_kind="percent_bps", adjustment_value=1_000
        )
        == 11_000
    )


def _rows(
    fake: FakeClient, ids: list[str], value: int = 500, kind: str = "delta_ngwee"
) -> list[Any]:
    listings = {r["id"]: r for r in fake.tables["vendor_listings"]}
    return build_bulk_price_rows(
        listing_ids=ids,
        listings_by_id=listings,
        vendor_id=VENDOR_A,
        adjustment_kind=kind,  # type: ignore[arg-type]
        adjustment_value=value,
    )


@pytest.mark.parametrize(
    ("listing_id", "value", "reason"),
    [
        (L_TIER, 500, SKIP_TIER_PRICING),
        (L_CMP, 500, SKIP_COMPARE_AT),  # 5_500 would no longer exceed compare-at 5_500
        (L_REMOVED, 500, SKIP_REMOVED),
        (L_RANGE, 500, SKIP_NOT_FIXED_PRICE),
        (L1, -10_000, SKIP_INVALID_PRICE),  # K0 is below the minimum price
        (L1, -20_000, SKIP_INVALID_PRICE),
        (L_FOREIGN, 500, SKIP_NOT_FOUND),  # another vendor's listing looks missing
        ("00000000-0000-0000-0000-000000000000", 500, SKIP_NOT_FOUND),
    ],
)
def test_each_guard_gives_a_per_row_reason(
    fake: FakeClient, listing_id: str, value: int, reason: str
) -> None:
    row = _rows(fake, [listing_id], value)[0]
    assert row.skip_reason == reason
    assert row.applied is False and row.new_price_ngwee is None


def test_non_editable_status_is_blocked(fake: FakeClient) -> None:
    fake.tables["vendor_listings"][0]["status"] = "pending_review"
    assert _rows(fake, [L1])[0].skip_reason == SKIP_NOT_EDITABLE


def test_prohibited_title_is_blocked(fake: FakeClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        bulk_price, "screen_listing", lambda **_k: MagicMock(allowed=False, reason="keyword")
    )
    assert _rows(fake, [L1])[0].skip_reason == SKIP_PROHIBITED


def test_below_typical_price_is_a_warning_not_a_block(fake: FakeClient) -> None:
    listing = fake.tables["vendor_listings"][0]
    listing["price_ngwee"] = 25_000
    listing["products"] = {"name": "Phone", "categories": {"path": "electronics/mobile-phones"}}
    row = _rows(fake, [L1], -24_000)[0]
    assert row.applied is True and row.new_price_ngwee == 1_000
    assert "price_below_category_floor" in row.warnings


def test_single_edit_and_bulk_share_one_guard_implementation() -> None:
    for module in (vendor_listings_manage, bulk_price):
        assert vars(module)["assert_compare_at_above_price"] is (
            price_guards.assert_compare_at_above_price
        )
        assert vars(module)["assert_listing_editable"] is price_guards.assert_listing_editable
    assert vars(bulk_price)["assert_price_allowed"] is price_guards.assert_price_allowed


# ------------------------------------------------------------------------------ preview
def test_preview_never_writes(vendor_a: TestClient, fake: FakeClient) -> None:
    before = copy.deepcopy(fake.tables)
    r = vendor_a.post(PREVIEW, headers=H, json=_body([L1, L_TIER, L_FOREIGN], op=None))
    assert r.status_code == 200
    lines = {line["listing_id"]: line for line in r.json()["lines"]}
    assert lines[L1]["new_price_ngwee"] == 10_500 and lines[L1]["skip_reason"] is None
    assert lines[L_TIER]["skip_reason"] == SKIP_TIER_PRICING
    assert lines[L_FOREIGN]["skip_reason"] == SKIP_NOT_FOUND
    assert r.json()["blocked_count"] == 2
    assert fake.tables == before
    assert fake.rpc_calls == [] and fake.direct_writes == []


# -------------------------------------------------------------------------------- apply
def test_apply_changes_every_row_and_records_actor_and_batch(
    vendor_a: TestClient, fake: FakeClient
) -> None:
    r = vendor_a.post(APPLY, headers=H, json=_body([L1, L2]))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["applied_count"] == 2 and body["idempotent_replay"] is False
    assert fake.price(L1) == 10_500 and fake.price(L2) == 20_500
    history = fake.tables["vendor_price_change_batch_items"]
    assert {h["listing_id"] for h in history} == {L1, L2}
    assert all(h["actor_user_id"] == USER_A and h["batch_id"] == body["batch_id"] for h in history)
    assert fake.direct_writes == []  # only the single RPC writes


def test_retry_with_same_operation_id_returns_the_original_result(
    vendor_a: TestClient, fake: FakeClient
) -> None:
    first = vendor_a.post(APPLY, headers=H, json=_body([L1, L2])).json()
    second = vendor_a.post(APPLY, headers=H, json=_body([L1, L2]))
    assert second.status_code == 200
    assert second.json()["idempotent_replay"] is True
    assert second.json()["batch_id"] == first["batch_id"]
    assert second.json()["applied_count"] == 2
    assert fake.price(L1) == 10_500 and fake.price(L2) == 20_500  # not applied twice
    assert len(fake.tables["vendor_price_change_batches"]) == 1
    assert len(fake.rpc_calls) == 1


def test_retry_after_prices_moved_still_replays_instead_of_rejecting(
    vendor_a: TestClient, fake: FakeClient
) -> None:
    vendor_a.post(APPLY, headers=H, json=_body([L_CMP], value=-100, op=OP))
    # Prices are now 4_900; a fresh guard run of "+500" would still pass, but a -100000 would not.
    again = vendor_a.post(APPLY, headers=H, json=_body([L_CMP], value=-100, op=OP))
    assert again.status_code == 200 and again.json()["idempotent_replay"] is True


def test_same_operation_id_with_a_different_request_is_refused(
    vendor_a: TestClient, fake: FakeClient
) -> None:
    vendor_a.post(APPLY, headers=H, json=_body([L1, L2], value=500))
    r = vendor_a.post(APPLY, headers=H, json=_body([L1, L2], value=900))
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "bulk_price_operation_reused"
    assert fake.price(L1) == 10_500


def test_concurrent_double_submit_returns_the_winner_not_a_500(
    vendor_a: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = vendor_a.post(APPLY, headers=H, json=_body([L1, L2])).json()
    # Both requests passed the "already applied?" lookup before either committed:
    monkeypatch.setattr(vendor_bulk_price, "_existing_batch", lambda *_a, **_k: None)
    second = vendor_a.post(APPLY, headers=H, json=_body([L1, L2]))
    assert second.status_code == 200
    assert second.json()["idempotent_replay"] is True
    assert second.json()["batch_id"] == first["batch_id"]
    assert fake.price(L1) == 10_500


# ---------------------------------------------------------------- all-or-nothing / guards
def test_one_guard_violating_row_rejects_the_whole_batch_with_row_reasons(
    vendor_a: TestClient, fake: FakeClient
) -> None:
    r = vendor_a.post(APPLY, headers=H, json=_body([L1, L_TIER, L_CMP, L_REMOVED]))
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "bulk_price_rejected"
    reasons = {x["listing_id"]: x["skip_reason"] for x in err["details"]["lines"]}
    assert reasons == {
        L_TIER: SKIP_TIER_PRICING,
        L_CMP: SKIP_COMPARE_AT,
        L_REMOVED: SKIP_REMOVED,
    }
    assert fake.price(L1) == 10_000  # the valid row was NOT applied
    assert fake.rpc_calls == [] and fake.tables["vendor_price_change_batches"] == []


def test_price_below_minimum_rejects_the_batch(vendor_a: TestClient, fake: FakeClient) -> None:
    r = vendor_a.post(APPLY, headers=H, json=_body([L1, L2], value=-10_000))
    assert r.status_code == 422
    assert r.json()["error"]["details"]["lines"][0]["skip_reason"] == SKIP_INVALID_PRICE
    assert fake.price(L1) == 10_000 and fake.price(L2) == 20_000


def test_other_vendors_listing_is_refused_and_nothing_changes(
    vendor_a: TestClient, fake: FakeClient
) -> None:
    r = vendor_a.post(APPLY, headers=H, json=_body([L1, L_FOREIGN]))
    assert r.status_code == 422
    lines = r.json()["error"]["details"]["lines"]
    assert [(x["listing_id"], x["skip_reason"]) for x in lines] == [(L_FOREIGN, SKIP_NOT_FOUND)]
    assert fake.price(L_FOREIGN) == 30_000 and fake.price(L1) == 10_000
    assert fake.rpc_calls == []


def test_database_refusing_a_row_rolls_the_whole_batch_back(
    vendor_a: TestClient, fake: FakeClient
) -> None:
    fake.fail_rpc_on_row = 1  # second row fails inside the transaction
    r = vendor_a.post(APPLY, headers=H, json=_body([L1, L2]))
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "bulk_price_stale"
    assert fake.price(L1) == 10_000 and fake.price(L2) == 20_000
    assert fake.tables["vendor_price_change_batches"] == []
    assert fake.tables["vendor_price_change_batch_items"] == []


def test_price_changed_since_preview_is_a_clean_conflict(
    vendor_a: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = vendor_bulk_price._compute_rows

    def racing(*args: Any, **kwargs: Any) -> Any:
        rows = real(*args, **kwargs)
        for listing in fake.tables["vendor_listings"]:  # vendor edits a price after we read it
            if listing["id"] == L2:
                listing["price_ngwee"] = 21_000
        return rows

    monkeypatch.setattr(vendor_bulk_price, "_compute_rows", racing)
    r = vendor_a.post(APPLY, headers=H, json=_body([L1, L2]))
    assert r.status_code == 409 and r.json()["error"]["code"] == "bulk_price_stale"
    assert fake.price(L1) == 10_000 and fake.price(L2) == 21_000


def test_unexpected_database_error_is_a_500_and_changes_nothing(
    vendor_a: TestClient, fake: FakeClient
) -> None:
    fake.fail_rpc_on_row = 0
    fake.rpc_error_code = "XX000"
    r = vendor_a.post(APPLY, headers=H, json=_body([L1, L2]))
    assert r.status_code == 500
    assert fake.price(L1) == 10_000 and fake.tables["vendor_price_change_batches"] == []


# ------------------------------------------------------------------------- authz/inputs
def test_non_vendor_is_refused(customer: TestClient, fake: FakeClient) -> None:
    assert customer.post(APPLY, headers=H, json=_body([L1])).status_code == 403
    assert customer.post(PREVIEW, headers=H, json=_body([L1], op=None)).status_code == 403
    assert fake.rpc_calls == []


@pytest.mark.parametrize(
    "payload",
    [
        {**_body([L1]), "adjustment_value": 0},
        {**_body([L1]), "adjustment_value": 10**12},
        {**_body([L1], kind="percent_bps", value=-10_000)},
        {**_body([L1]), "operation_id": "not-a-uuid"},
        {**_body([L1]), "vendor_id": VENDOR_B},
        {**_body([L1]), "adjustment_value": 1.5},
        {**_body([])},
        {**_body([str(uuid4()) for _ in range(201)])},
    ],
)
def test_bad_inputs_are_rejected_before_any_write(
    vendor_a: TestClient, fake: FakeClient, payload: dict[str, Any]
) -> None:
    assert vendor_a.post(APPLY, headers=H, json=payload).status_code in (400, 422)
    assert fake.rpc_calls == []


# ------------------------------------------------------- review fixes (a), (b), (c), (d)
def test_same_operation_id_with_a_different_listing_set_is_not_a_replay(
    vendor_a: TestClient, fake: FakeClient
) -> None:
    # Same kind, value and listing count as the first call, but another set of listings.
    assert vendor_a.post(APPLY, headers=H, json=_body([L1, L2])).status_code == 200
    r = vendor_a.post(APPLY, headers=H, json=_body([L1, L_CMP], value=500))
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "bulk_price_operation_reused"
    assert fake.price(L_CMP) == 5_000  # untouched


def test_listing_order_and_duplicates_do_not_change_the_request_fingerprint(
    vendor_a: TestClient, fake: FakeClient
) -> None:
    first = vendor_a.post(APPLY, headers=H, json=_body([L1, L2])).json()
    again = vendor_a.post(APPLY, headers=H, json=_body([L2, L1, L2]))
    assert again.status_code == 200
    assert again.json()["idempotent_replay"] is True
    assert again.json()["batch_id"] == first["batch_id"]


def test_guards_are_rechecked_inside_the_transaction(
    vendor_a: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = vendor_bulk_price._compute_rows

    def racing(*args: Any, **kwargs: Any) -> Any:
        rows = real(*args, **kwargs)
        for listing in fake.tables["vendor_listings"]:  # changes after the API read it
            if listing["id"] == L2:
                listing["status"] = "removed"
            if listing["id"] == L1:
                listing["price_tiers"] = [{"min_qty": 5, "price_ngwee": 100}]
        return rows

    monkeypatch.setattr(vendor_bulk_price, "_compute_rows", racing)
    r = vendor_a.post(APPLY, headers=H, json=_body([L1, L2]))
    assert r.status_code == 422 and r.json()["error"]["code"] == "bulk_price_guard_failed"
    assert fake.price(L1) == 10_000 and fake.price(L2) == 20_000
    assert fake.tables["vendor_price_change_batches"] == []


def test_rows_are_sent_and_locked_in_listing_id_order(
    vendor_a: TestClient, fake: FakeClient
) -> None:
    assert vendor_a.post(APPLY, headers=H, json=_body([L2, L1])).status_code == 200
    sent = [item["listing_id"] for item in fake.rpc_calls[0]["p_items"]]
    assert sent == sorted(sent)
    assert fake.lock_order == sorted(fake.lock_order)


def test_two_hundred_ids_are_looked_up_in_small_chunks(
    vendor_a: TestClient, fake: FakeClient
) -> None:
    ids = [str(uuid4()) for _ in range(199)] + [L1]
    r = vendor_a.post(PREVIEW, headers=H, json=_body(ids, op=None))
    assert r.status_code == 200 and len(r.json()["lines"]) == 200
    assert fake.in_sizes and max(fake.in_sizes) <= 50
    assert sum(fake.in_sizes) == 200


def test_apply_refreshes_customer_pages_once_and_replay_or_rejection_do_not(
    vendor_a: TestClient, fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    async def fake_refresh(_client: object, *, listing_ids: list[str]) -> None:
        calls.append(listing_ids)

    monkeypatch.setattr("app.routers.vendor_bulk_price.revalidate_listings_change", fake_refresh)
    assert vendor_a.post(APPLY, headers=H, json=_body([L1, L2])).status_code == 200
    assert vendor_a.post(APPLY, headers=H, json=_body([L1, L2])).status_code == 200
    assert vendor_a.post(APPLY, headers=H, json=_body([L1, L_FOREIGN], op=None)).status_code >= 400
    assert calls == [sorted([L1, L2])]
