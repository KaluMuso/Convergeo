"""Money-path sweep: coupon store/manage failure paths and vendor-funded safety (fakes only)."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest
from app.errors import AppError
from app.services.coupons import manage, store
from app.services.coupons.rules import CouponError
from postgrest.exceptions import APIError

VENDOR = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
OTHER_VENDOR = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
LISTING = "cccccccc-cccc-cccc-cccc-cccccccccccc"
COUPON = "dddddddd-dddd-dddd-dddd-dddddddddddd"
USER = "11111111-1111-1111-1111-111111111111"


class _Q:
    def __init__(self, db: _Client, table: str) -> None:
        self.db, self.table = db, table
        self.filters: list[tuple[str, str, Any]] = []
        self.op = "select"
        self.payload: Any = None
        self.single = False

    def select(self, *_a: Any, **_k: Any) -> _Q:
        return self

    def insert(self, payload: Any) -> _Q:
        self.op, self.payload = "insert", payload
        return self

    def update(self, payload: Any) -> _Q:
        self.op, self.payload = "update", payload
        return self

    def eq(self, c: str, v: Any) -> _Q:
        self.filters.append(("eq", c, v))
        return self

    def neq(self, c: str, v: Any) -> _Q:
        self.filters.append(("neq", c, v))
        return self

    def in_(self, c: str, v: Any) -> _Q:
        self.filters.append(("in", c, list(v)))
        return self

    def order(self, *_a: Any, **_k: Any) -> _Q:
        return self

    def limit(self, *_a: Any) -> _Q:
        return self

    def maybe_single(self) -> _Q:
        self.single = True
        return self

    def execute(self) -> Any:
        self.db.calls.append((self.table, self.op, self.payload, list(self.filters)))
        if self.table in self.db.raise_on:
            raise self.db.raise_on[self.table]
        if self.op == "insert":
            data = self.db.insert_result.get(self.table)
            return SimpleNamespace(data=data if data is not None else [self.payload])
        rows = [r for r in self.db.tables.get(self.table, []) if self._ok(r)]
        if self.op == "update":
            return SimpleNamespace(data=[{**r, **self.payload} for r in rows])
        return SimpleNamespace(data=(rows[0] if rows else None) if self.single else rows)

    def _ok(self, row: dict[str, Any]) -> bool:
        for op, c, v in self.filters:
            if op == "eq" and row.get(c) != v:
                return False
            if op == "neq" and row.get(c) == v:
                return False
            if op == "in" and row.get(c) not in v:
                return False
        return True


class _Client:
    def __init__(self, **tables: list[dict[str, Any]]) -> None:
        self.tables = tables
        self.calls: list[Any] = []
        self.raise_on: dict[str, Exception] = {}
        self.insert_result: dict[str, Any] = {}

    @property
    def client(self) -> _Client:
        return self

    def table(self, name: str) -> _Q:
        return _Q(self, name)


def _coupon_row(**kw: Any) -> dict[str, Any]:
    base = {
        "id": COUPON,
        "code": "K2OFF",
        "title": None,
        "kind": "fixed",
        "amount_ngwee": 200,
        "funder": "vendor",
        "vendor_id": VENDOR,
        "scope": "vendor",
        "scope_vendor_id": VENDOR,
        "min_spend_ngwee": 0,
        "starts_at": "2026-12-05T00:00:00+02:00",
        "total_limit": 1,
        "per_user_limit": 1,
        "uses_count": 0,
        "source": "vendor",
        "status": "active",
    }
    return {**base, **kw}


def _req(**kw: Any) -> manage.CouponCreateRequest:
    data: dict[str, Any] = {
        "code": "k2 off",
        "kind": "fixed",
        "amount_ngwee": 200,
        "starts_on": date(2026, 12, 6),
        "total_limit": 1,
    }
    return manage.CouponCreateRequest(**{**data, **kw})


# --- flag gate: fail closed -------------------------------------------------


def test_flag_enabled_false_when_row_missing_or_off() -> None:
    assert store.flag_enabled(_Client(feature_flags=[]), "coupons") is False
    assert (
        store.flag_enabled(
            _Client(feature_flags=[{"flag": "coupons", "enabled": False}]), "coupons"
        )
        is False
    )


def test_flag_enabled_true_when_on() -> None:
    db = _Client(feature_flags=[{"flag": "coupons", "enabled": True}])
    assert store.flag_enabled(db, "coupons") is True
    store.require_flag(db, "coupons")


def test_flag_read_error_fails_closed() -> None:
    db = _Client()
    db.raise_on["feature_flags"] = RuntimeError("db down")
    assert store.flag_enabled(db, "coupons") is False
    with pytest.raises(AppError) as exc:
        store.require_flag(db, "coupons")
    assert exc.value.http_status == 404
    assert exc.value.code == "feature_disabled"


# --- code normalisation / row parsing --------------------------------------


def test_normalize_code_strips_spaces_and_uppercases() -> None:
    assert store.normalize_code(" k2 off ") == "K2OFF"


@pytest.mark.parametrize("raw", ["", "ab", "-LEAD", "bad_code", "x" * 33, "ZM$10"])
def test_normalize_code_rejects_bad_codes(raw: str) -> None:
    with pytest.raises(CouponError) as exc:
        store.normalize_code(raw)
    assert exc.value.code == "coupon.not_found"


def test_rule_from_row_requires_start_date() -> None:
    with pytest.raises(CouponError) as exc:
        store.rule_from_row(_coupon_row(starts_at=None))
    assert exc.value.code == "coupon.inactive"


def test_rule_from_row_defaults_are_conservative() -> None:
    rule = store.rule_from_row(
        _coupon_row(funder="weird", status=None, per_user_limit=None, uses_count=True)
    )
    assert rule.funder == "platform"
    assert rule.status == "paused"
    assert rule.per_user_limit == 1
    assert rule.uses_count == 0  # bool is not an int


def test_rule_from_row_vendor_funded_keeps_vendor() -> None:
    rule = store.rule_from_row(_coupon_row(ends_at="2026-12-07T00:00:00Z"))
    assert (rule.funder, rule.vendor_id, rule.amount_ngwee) == ("vendor", VENDOR, 200)
    assert rule.ends_at is not None


def test_load_coupon_by_code_and_id_not_found() -> None:
    db = _Client(coupons=[])
    with pytest.raises(CouponError):
        store.load_coupon_by_code(db, "NOPE")
    with pytest.raises(CouponError):
        store.load_coupon_by_id(db, COUPON)


def test_load_coupon_roundtrip() -> None:
    db = _Client(coupons=[_coupon_row()])
    assert store.load_coupon_by_code(db, "K2OFF").id == COUPON
    assert store.load_coupon_by_id(db, COUPON).code == "K2OFF"


# --- single-use precheck ----------------------------------------------------


def test_precheck_blocks_second_use_by_same_user() -> None:
    db = _Client(coupon_redemptions=[{"coupon_id": COUPON, "user_id": USER, "status": "applied"}])
    rule = store.rule_from_row(_coupon_row(total_limit=5))
    with pytest.raises(CouponError) as exc:
        store.precheck_limits(db, rule, user_id=USER)
    assert exc.value.code == "coupon.already_used"


def test_precheck_blocks_total_limit_reached_for_other_user() -> None:
    db = _Client(
        coupon_redemptions=[{"coupon_id": COUPON, "user_id": "someone-else", "status": "reserved"}]
    )
    rule = store.rule_from_row(_coupon_row())  # total_limit=1
    with pytest.raises(CouponError) as exc:
        store.precheck_limits(db, rule, user_id=USER)
    assert exc.value.code == "coupon.limit_reached"


def test_precheck_ignores_released_redemptions_and_allows_first_use() -> None:
    db = _Client(coupon_redemptions=[{"coupon_id": COUPON, "user_id": USER, "status": "released"}])
    store.precheck_limits(db, store.rule_from_row(_coupon_row()), user_id=USER)


def test_precheck_unlimited_total_allows_other_users() -> None:
    db = _Client(
        coupon_redemptions=[{"coupon_id": COUPON, "user_id": "o", "status": "applied"}] * 50
    )
    store.precheck_limits(db, store.rule_from_row(_coupon_row(total_limit=None)), user_id=USER)


# --- discount lines ---------------------------------------------------------


def test_build_discount_lines_without_categories_skips_lookup() -> None:
    db = _Client()
    lines = store.build_discount_lines(db, [(LISTING, VENDOR, 1000)], needs_categories=False)
    assert db.calls == []
    assert lines[0].line_total_ngwee == 1000
    assert lines[0].category_ids == frozenset()


def test_category_ancestry_walks_parents_and_survives_cycles() -> None:
    cat_a, cat_b = "a" * 36, "b" * 36
    db = _Client(
        vendor_listings=[{"id": LISTING, "product_id": "p1"}],
        products=[{"id": "p1", "category_id": cat_a}],
        categories=[{"id": cat_a, "parent_id": cat_b}, {"id": cat_b, "parent_id": cat_a}],
    )
    assert store.load_category_ancestry(db, [LISTING]) == {LISTING: frozenset({cat_a, cat_b})}
    assert store.load_category_ancestry(db, []) == {}


def test_category_ancestry_listing_without_product_has_no_categories() -> None:
    db = _Client(vendor_listings=[{"id": LISTING, "product_id": None}], categories=[])
    assert store.load_category_ancestry(db, [LISTING]) == {LISTING: frozenset()}


# --- error mapping ----------------------------------------------------------


@pytest.mark.parametrize(
    ("marker", "code"),
    [
        ("COUPON_LIMIT:total", "coupon.limit_reached"),
        ("COUPON_LIMIT:user", "coupon.already_used"),
        ("COUPON_BUDGET:exhausted", "coupon.budget_exhausted"),
        ("COUPON_INVALID:inactive", "coupon.inactive"),
        ("COUPON_INVALID:expired", "coupon.expired"),
        ("COUPON_INVALID:not_started", "coupon.not_started"),
        ("COUPON_INVALID:anything_else", "coupon.changed"),
        ("ERROR: COUPON_LIMIT:surprise", "coupon.changed"),
    ],
)
def test_map_reservation_error(marker: str, code: str) -> None:
    err = store.map_reservation_error(f"P0001 {marker}")
    assert err is not None
    assert (err.code, err.http_status) == (code, 409)


def test_map_reservation_error_ignores_unrelated_errors() -> None:
    assert store.map_reservation_error("deadlock detected") is None
    assert store.map_reservation_error("") is None


def test_coupon_app_error_not_found_is_404() -> None:
    assert store.coupon_app_error(CouponError("coupon.not_found")).http_status == 404
    assert store.coupon_app_error(CouponError("coupon.expired")).http_status == 409


# --- build_coupon_row: vendor-funded K2 single use -------------------------


def test_vendor_k2_single_use_row() -> None:
    row = manage.build_coupon_row(
        _req(), funder="vendor", vendor_id=VENDOR, actor_id=USER, today=date(2026, 12, 5)
    )
    assert row["code"] == "K2OFF"
    assert (row["kind"], row["amount_ngwee"], row["percent_bps"]) == ("fixed", 200, None)
    assert (row["funder"], row["source"], row["vendor_id"]) == ("vendor", "vendor", VENDOR)
    assert (row["scope"], row["scope_vendor_id"]) == ("vendor", VENDOR)
    assert (row["total_limit"], row["per_user_limit"]) == (1, 1)
    assert row["ends_at"] is None
    assert row["status"] == "active"


def test_vendor_cannot_widen_scope_to_category_or_other_vendor() -> None:
    for scope in ("category", "listing"):
        with pytest.raises(AppError):  # category, or listing without scope_id
            manage.build_coupon_row(
                _req(scope=scope),
                funder="vendor",
                vendor_id=VENDOR,
                actor_id=USER,
            )


def test_vendor_scope_vendor_id_is_forced_to_own_shop() -> None:
    row = manage.build_coupon_row(
        _req(scope="vendor", scope_id=OTHER_VENDOR),
        funder="vendor",
        vendor_id=VENDOR,
        actor_id=USER,
    )
    assert row["scope_vendor_id"] == VENDOR


def test_vendor_listing_scope_sets_listing() -> None:
    row = manage.build_coupon_row(
        _req(scope="listing", scope_id=LISTING),
        funder="vendor",
        vendor_id=VENDOR,
        actor_id=USER,
    )
    assert (row["scope"], row["scope_listing_id"], row["scope_vendor_id"]) == (
        "listing",
        LISTING,
        None,
    )


def test_percent_over_vendor_cap_rejected() -> None:
    with pytest.raises(AppError) as exc:
        manage.build_coupon_row(
            _req(kind="percent", percent_bps=6000, amount_ngwee=None),
            funder="vendor",
            vendor_id=VENDOR,
            actor_id=USER,
            max_percent_bps=5000,
        )
    assert exc.value.http_status == 422
    assert exc.value.details["message_key"].endswith("percentTooHigh")


@pytest.mark.parametrize(
    "kw",
    [
        {"kind": "percent", "percent_bps": None, "amount_ngwee": None},
        {"kind": "percent", "percent_bps": 500, "amount_ngwee": 200},
        {"kind": "fixed", "amount_ngwee": None},
        {"kind": "fixed", "amount_ngwee": 200, "percent_bps": 500},
    ],
)
def test_kind_and_amount_mismatches_rejected(kw: dict[str, Any]) -> None:
    with pytest.raises(AppError):
        manage.build_coupon_row(_req(**kw), funder="vendor", vendor_id=VENDOR, actor_id=USER)


def test_end_before_start_and_already_past_rejected() -> None:
    with pytest.raises(AppError):
        manage.build_coupon_row(
            _req(ends_on=date(2026, 12, 1)), funder="vendor", vendor_id=VENDOR, actor_id=USER
        )
    with pytest.raises(AppError):
        manage.build_coupon_row(
            _req(starts_on=date(2026, 11, 1), ends_on=date(2026, 11, 30)),
            funder="vendor",
            vendor_id=VENDOR,
            actor_id=USER,
            today=date(2026, 12, 5),
        )


def test_end_date_is_inclusive_whole_day() -> None:
    row = manage.build_coupon_row(
        _req(ends_on=date(2026, 12, 6)), funder="vendor", vendor_id=VENDOR, actor_id=USER
    )
    # Lusaka midnight start of 6 Dec + 1 day = 00:00 on 7 Dec local
    assert row["starts_at"].startswith("2026-12-06T00:00:00+02:00")
    assert row["ends_at"].startswith("2026-12-07T00:00:00+02:00")


def test_bad_code_rejected() -> None:
    with pytest.raises(AppError) as exc:
        manage.build_coupon_row(_req(code="$$$"), funder="vendor", vendor_id=VENDOR, actor_id=USER)
    assert exc.value.details["field"] == "code"


def test_platform_scopes_and_missing_scope_id() -> None:
    row = manage.build_coupon_row(
        _req(scope="category", scope_id="e" * 36), funder="platform", vendor_id=None, actor_id=USER
    )
    assert (row["source"], row["vendor_id"], row["scope_category_id"]) == ("admin", None, "e" * 36)
    with pytest.raises(AppError):
        manage.build_coupon_row(
            _req(scope="category"), funder="platform", vendor_id=None, actor_id=USER
        )


def test_request_model_rejects_unknown_and_nonpositive_fields() -> None:
    with pytest.raises(ValueError):
        _req(amount_ngwee=0)
    with pytest.raises(ValueError):
        _req(total_limit=0)
    with pytest.raises(ValueError):
        manage.CouponCreateRequest(
            code="ABC",
            kind="fixed",
            amount_ngwee=1,
            starts_on=date(2026, 12, 6),
            funder="x",  # type: ignore[call-arg]
        )


# --- vendor_max_percent_bps ------------------------------------------------


@pytest.mark.parametrize("value", [None, 0, -5, 10_001, "50", True and "x"])
def test_vendor_max_percent_falls_back_on_bad_config(value: Any) -> None:
    db = _Client(platform_config=[{"key": "vendor_coupon_max_percent_bps", "value": value}])
    assert manage.vendor_max_percent_bps(db) == manage.DEFAULT_VENDOR_MAX_PERCENT_BPS


def test_vendor_max_percent_uses_valid_config_and_survives_read_error() -> None:
    db = _Client(platform_config=[{"key": "vendor_coupon_max_percent_bps", "value": 2000}])
    assert manage.vendor_max_percent_bps(db) == 2000
    db.raise_on["platform_config"] = RuntimeError("x")
    assert manage.vendor_max_percent_bps(db) == manage.DEFAULT_VENDOR_MAX_PERCENT_BPS


# --- insert / list / status -------------------------------------------------


def test_insert_coupon_writes_audit_row() -> None:
    db = _Client(audit_log=[])
    row = manage.build_coupon_row(_req(), funder="vendor", vendor_id=VENDOR, actor_id=USER)
    db.insert_result["coupons"] = [_coupon_row()]
    out = manage.insert_coupon(db, row, actor_id=USER)
    assert out.id == COUPON
    audits = [c for c in db.calls if c[0] == "audit_log"]
    assert audits and audits[0][2]["action"] == "coupon.created"


def test_insert_coupon_duplicate_code_is_409() -> None:
    db = _Client()
    db.raise_on["coupons"] = APIError(
        {"message": "dup", "code": "23505", "details": "", "hint": ""}
    )
    with pytest.raises(AppError) as exc:
        manage.insert_coupon(db, {"code": "K2OFF"}, actor_id=USER)
    assert (exc.value.http_status, exc.value.code) == (409, "coupon.code_taken")


def test_insert_coupon_other_db_error_propagates() -> None:
    db = _Client()
    db.raise_on["coupons"] = APIError({"message": "x", "code": "42501", "details": "", "hint": ""})
    with pytest.raises(APIError):
        manage.insert_coupon(db, {"code": "K2OFF"}, actor_id=USER)


def test_insert_coupon_empty_response_is_500_and_no_audit() -> None:
    db = _Client()
    db.insert_result["coupons"] = []
    with pytest.raises(AppError) as exc:
        manage.insert_coupon(db, {"code": "K2OFF"}, actor_id=USER)
    assert exc.value.http_status == 500
    assert not [c for c in db.calls if c[0] == "audit_log"]


def test_list_coupons_scopes_to_vendor_or_platform() -> None:
    db = _Client(
        coupons=[
            _coupon_row(),
            _coupon_row(id="x2", vendor_id=OTHER_VENDOR),
            _coupon_row(id="x3", funder="platform", vendor_id=None),
            _coupon_row(id="x4", source="birthday"),
        ]
    )
    mine = manage.list_coupons(db, vendor_id=VENDOR)
    assert [c.id for c in mine.coupons] == [COUPON]  # birthday source filtered out
    platform = manage.list_coupons(db, vendor_id=None)
    assert [c.id for c in platform.coupons] == ["x3"]


def test_set_status_other_vendors_coupon_is_404_and_untouched() -> None:
    db = _Client(coupons=[_coupon_row(vendor_id=OTHER_VENDOR)], audit_log=[])
    with pytest.raises(AppError) as exc:
        manage.set_coupon_status(
            db, coupon_id=COUPON, status="paused", actor_id=USER, vendor_id=VENDOR
        )
    assert exc.value.http_status == 404
    assert not [c for c in db.calls if c[1] == "update"]


def test_set_status_vendor_cannot_touch_platform_coupon_and_vice_versa() -> None:
    db = _Client(coupons=[_coupon_row(funder="platform", vendor_id=None)])
    with pytest.raises(AppError):
        manage.set_coupon_status(
            db, coupon_id=COUPON, status="paused", actor_id=USER, vendor_id=VENDOR
        )
    db2 = _Client(coupons=[_coupon_row()])
    with pytest.raises(AppError):  # admin path only sees funder=platform
        manage.set_coupon_status(
            db2, coupon_id=COUPON, status="paused", actor_id=USER, vendor_id=None
        )


def test_set_status_archived_cannot_reopen_but_can_stay_archived() -> None:
    db = _Client(coupons=[_coupon_row(status="archived")], audit_log=[])
    with pytest.raises(AppError) as exc:
        manage.set_coupon_status(
            db, coupon_id=COUPON, status="active", actor_id=USER, vendor_id=VENDOR
        )
    assert (exc.value.http_status, exc.value.code) == (409, "coupon.archived")
    out = manage.set_coupon_status(
        db, coupon_id=COUPON, status="archived", actor_id=USER, vendor_id=VENDOR
    )
    assert out.status == "archived"


def test_set_status_pause_audits_before_after() -> None:
    db = _Client(coupons=[_coupon_row()], audit_log=[])
    out = manage.set_coupon_status(
        db, coupon_id=COUPON, status="paused", actor_id=USER, vendor_id=VENDOR
    )
    assert out.status == "paused"
    audit = next(c for c in db.calls if c[0] == "audit_log")[2]
    assert audit["before"] == {"status": "active"}
    assert audit["after"] == {"status": "paused"}


def test_assert_vendor_owns_listing() -> None:
    db = _Client(vendor_listings=[{"id": LISTING, "vendor_id": VENDOR}])
    manage.assert_vendor_owns_listing(db, vendor_id=VENDOR, listing_id=LISTING)
    with pytest.raises(AppError) as exc:
        manage.assert_vendor_owns_listing(db, vendor_id=OTHER_VENDOR, listing_id=LISTING)
    assert exc.value.http_status == 422


def test_coupon_out_scope_id_by_scope() -> None:
    out = manage.coupon_out(_coupon_row(scope="listing", scope_listing_id=LISTING))
    assert out.scope_id == LISTING
    assert manage.coupon_out(_coupon_row(scope="all")).scope_id is None
