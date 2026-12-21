"""Founding-vendor offer: per-vendor commission override with an end date.

Failure-path coverage (every test here fails on code without the override feature):
expired / not-yet-started / revoked / no override, overlap, non-admin refused, audit rows,
and that an order placed under an override keeps that rate after the override ends.
"""

from __future__ import annotations

import copy
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.main import create_app
from app.services.commissions.engine import compute_order_commission
from app.services.commissions.overrides import load_active_overrides, resolve_active_overrides
from app.services.orders import create as create_mod
from app.services.orders.create import (
    CartLineInput,
    VendorFulfilmentInput,
    _build_commission_snapshot,
    create_orders_atomic,
)
from fastapi.testclient import TestClient
from tests.test_admin_config import USER_ID, VALID_TOKEN, _mock_roles, _mock_verify

NOW = datetime(2026, 12, 14, 8, 0, tzinfo=UTC)
VENDOR = "33333333-3333-3333-3333-333333333333"
OTHER_VENDOR = "55555555-5555-5555-5555-555555555555"
LISTING = "44444444-4444-4444-4444-444444444444"
CUSTOMER = "11111111-1111-1111-1111-111111111111"
PRICE = 100_000  # K1,000.00


def _row(
    *,
    start: datetime,
    end: datetime,
    bps: int = 0,
    revoked: bool = False,
    vendor: str = VENDOR,
    oid: str | None = None,
) -> dict[str, Any]:
    return {
        "id": oid or str(uuid.uuid4()),
        "vendor_id": vendor,
        "rate_bps": bps,
        "starts_at": start.isoformat(),
        "ends_at": end.isoformat(),
        "revoked_at": NOW.isoformat() if revoked else None,
    }


def _line() -> CartLineInput:
    return CartLineInput(
        cart_item_id=str(uuid.uuid4()),
        listing_id=LISTING,
        vendor_id=VENDOR,
        qty=1,
        unit_price_ngwee=PRICE,
        title_snapshot="Phone",
    )


def _snapshot(override: tuple[int, str | None] | None) -> dict[str, Any]:
    return _build_commission_snapshot(
        lines=[_line()],
        commission_keys={LISTING: "electronics"},
        commission_rates={"electronics": 800, "default": 800},
        vendor_override=override,
    )


# --------------------------------------------------------------------------- #
# resolution + snapshot
# --------------------------------------------------------------------------- #
def test_active_override_wins_and_zeroes_commission() -> None:
    active = resolve_active_overrides(
        [_row(start=NOW - timedelta(days=1), end=NOW + timedelta(days=59), oid="ovr-1")],
        now=NOW,
    )
    snap = _snapshot(active[VENDOR])
    line = snap["lines"][0]
    assert line["rate_bps"] == 0
    assert line["rate_override"] == {
        "kind": "vendor_override",
        "override_id": "ovr-1",
        "category_rate_bps": 800,
    }
    assert compute_order_commission(snap).commission_ngwee == 0


def test_no_override_uses_category_rate() -> None:
    assert resolve_active_overrides([], now=NOW) == {}
    snap = _snapshot(None)
    assert snap["lines"][0]["rate_bps"] == 800
    assert "rate_override" not in snap["lines"][0]
    assert compute_order_commission(snap).commission_ngwee == 8_000


@pytest.mark.parametrize(
    "row",
    [
        _row(start=NOW - timedelta(days=61), end=NOW - timedelta(days=1)),  # expired
        _row(start=NOW - timedelta(days=61), end=NOW),  # ends exactly now (exclusive)
        _row(start=NOW + timedelta(days=1), end=NOW + timedelta(days=61)),  # not started
        _row(start=NOW - timedelta(days=1), end=NOW + timedelta(days=59), revoked=True),
        _row(start=NOW - timedelta(days=1), end=NOW + timedelta(days=59), vendor=OTHER_VENDOR),
    ],
    ids=["expired", "ends-now", "not-started", "revoked", "other-vendor"],
)
def test_inactive_override_is_ignored(row: dict[str, Any]) -> None:
    active = resolve_active_overrides([row], now=NOW)
    assert VENDOR not in active
    assert _snapshot(active.get(VENDOR))["lines"][0]["rate_bps"] == 800


def test_overlapping_rows_resolve_deterministically_to_lowest_rate() -> None:
    rows = [
        _row(start=NOW - timedelta(days=1), end=NOW + timedelta(days=5), bps=400, oid="a"),
        _row(start=NOW - timedelta(days=2), end=NOW + timedelta(days=9), bps=100, oid="b"),
    ]
    assert resolve_active_overrides(rows, now=NOW)[VENDOR] == (100, "b")
    assert resolve_active_overrides(list(reversed(rows)), now=NOW)[VENDOR] == (100, "b")


def test_nonzero_override_is_never_stacked_with_a_supplies_surcharge() -> None:
    snap = _snapshot((200, "o"))
    snap["lines"][0]["wholesale"] = True
    assert compute_order_commission(snap).lines[0].effective_rate_bps == 200


def test_placed_order_keeps_override_rate_after_it_expires() -> None:
    row = _row(start=NOW - timedelta(days=1), end=NOW + timedelta(days=1))
    snap = _snapshot(resolve_active_overrides([row], now=NOW)[VENDOR])
    # Two days later the override is gone, but the order's own snapshot decides.
    later = NOW + timedelta(days=2)
    assert VENDOR not in resolve_active_overrides([row], now=later)
    assert compute_order_commission(copy.deepcopy(snap)).commission_ngwee == 0


def test_lookup_failure_falls_back_to_category_rates() -> None:
    client = MagicMock()
    client.table.side_effect = RuntimeError("relation does not exist")
    assert load_active_overrides(client, [VENDOR], now=NOW) == {}


def test_loader_only_returns_active_rows() -> None:
    rows = [
        _row(start=NOW - timedelta(days=61), end=NOW - timedelta(days=1)),
        _row(start=NOW - timedelta(days=1), end=NOW + timedelta(days=1), oid="live"),
    ]
    client = MagicMock()
    client.table.return_value.select.return_value.in_.return_value.execute.return_value = MagicMock(
        data=rows
    )
    assert load_active_overrides(client, [VENDOR], now=NOW) == {VENDOR: (0, "live")}


def test_order_creation_snapshots_the_active_override() -> None:
    sent: list[str] = []

    def fake_run(script: str) -> Any:
        sent.append(script)
        return MagicMock(ok=True, rows=[], error=None)

    session_id = str(uuid.uuid4())
    group = {
        "id": session_id,
        "status": "pending",
        "idempotency_key": f"chk-{session_id}",
        "subtotal_ngwee": PRICE,
        "delivery_fee_ngwee": 0,
        "total_ngwee": PRICE,
    }
    with (
        patch.object(create_mod, "run_sql_script", fake_run),
        patch.object(create_mod, "_fetch_existing_by_idempotency_key", return_value=None),
        patch.object(create_mod, "_fetch_checkout_session", return_value=group),
        patch.object(create_mod, "_session_expired", return_value=False),
        patch.object(create_mod, "_load_commission_rates", return_value={"default": 800}),
        patch.object(create_mod, "_load_listing_commission_keys", return_value={}),
        patch.object(create_mod, "_load_product_ids", return_value={}),
        patch.object(create_mod, "_load_vendor_owner_ids", return_value={}),
        patch.object(create_mod, "_load_product_names", return_value={}),
        patch.object(create_mod, "_load_orders_for_group", return_value=()),
        patch.object(create_mod, "load_active_overrides", return_value={VENDOR: (0, "ovr-wired")}),
    ):
        create_orders_atomic(
            client=MagicMock(),
            customer_id=CUSTOMER,
            session_id=session_id,
            idempotency_key="k",
            payment_method="momo",
            cart_lines=[_line()],
            vendor_groups=[
                VendorFulfilmentInput(
                    vendor_id=VENDOR,
                    fulfilment="pickup",
                    delivery_zone=None,
                    delivery_fee_ngwee=0,
                    subtotal_ngwee=PRICE,
                )
            ],
        )
    script = sent[-1]
    assert "ovr-wired" in script
    import re

    assert re.search(r'"rate_bps":\s*0\b', script)
    assert not re.search(r'"rate_bps":\s*800', script)


# --------------------------------------------------------------------------- #
# admin endpoints
# --------------------------------------------------------------------------- #
class _Query:
    def __init__(self, store: _Store, name: str) -> None:
        self.store, self.name = store, name
        self.filters: list[tuple[str, Any]] = []
        self.payload: dict[str, Any] | None = None
        self.op = "select"

    def select(self, *_a: Any) -> _Query:
        return self

    def order(self, *_a: Any) -> _Query:
        return self

    def eq(self, key: str, value: Any) -> _Query:
        self.filters.append((key, value))
        return self

    def insert(self, payload: dict[str, Any]) -> _Query:
        self.op, self.payload = "insert", payload
        return self

    def update(self, payload: dict[str, Any]) -> _Query:
        self.op, self.payload = "update", payload
        return self

    def execute(self) -> MagicMock:
        table = self.store.tables.setdefault(self.name, [])
        if self.op == "insert":
            assert self.payload is not None
            row = {
                "id": str(uuid.uuid4()),
                "created_at": NOW.isoformat(),
                "revoked_at": None,
                "revoked_by": None,
                **self.payload,
            }
            table.append(row)
            return MagicMock(data=[copy.deepcopy(row)])
        rows = [r for r in table if all(str(r.get(k)) == str(v) for k, v in self.filters)]
        if self.op == "update":
            assert self.payload is not None
            for row in rows:
                row.update(self.payload)
        return MagicMock(data=copy.deepcopy(rows))


class _Store:
    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {"vendors": [{"id": VENDOR}]}
        self.audit: list[dict[str, Any]] = []

    @property
    def overrides(self) -> list[dict[str, Any]]:
        return self.tables.setdefault("vendor_commission_overrides", [])


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> _Store:
    st = _Store()

    class _Audit:
        def insert(self, row: dict[str, Any]) -> Any:
            st.audit.append(row)
            return MagicMock(execute=lambda: MagicMock(data=[{**row, "id": "a" * 8}]))

    class _Svc:
        def __init__(self) -> None:
            self.client = MagicMock()
            self.client.table.side_effect = lambda n: (
                _Audit() if n == "audit_log" else _Query(st, n)
            )

    svc = _Svc()
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: svc)
    monkeypatch.setattr("app.core.admin_audit.get_supabase_service_client", lambda: svc)
    return st


@pytest.fixture
def api() -> Generator[TestClient, None, None]:
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


H = {"Authorization": f"Bearer {VALID_TOKEN}"}
URL = "/admin/config/vendor-commission-overrides"


def _body(**over: Any) -> dict[str, Any]:
    ends = (datetime.now(UTC) + timedelta(days=60)).isoformat()
    return {
        "vendor_id": VENDOR,
        "rate_bps": 0,
        "ends_at": ends,
        "reason": "Founding vendor",
        **over,
    }


def test_admin_creates_override_and_audit_row_is_written(
    api: TestClient, store: _Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    res = api.post(URL, headers=H, json=_body())
    assert res.status_code == 201, res.text
    assert res.json()["rate_bps"] == 0
    assert store.overrides[0]["created_by"] == USER_ID
    assert [a["action"] for a in store.audit] == ["config.vendor_commission_override.create"]
    assert store.audit[0]["entity_id"] == store.overrides[0]["id"]


@pytest.mark.parametrize("roles", [frozenset(), frozenset({"vendor"}), frozenset({"customer"})])
def test_non_admin_is_refused_and_nothing_written(
    api: TestClient, store: _Store, monkeypatch: pytest.MonkeyPatch, roles: frozenset[str]
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: roles})
    assert api.post(URL, headers=H, json=_body()).status_code == 403
    assert api.get(URL, headers=H).status_code == 403
    assert store.overrides == []
    assert not any(a["action"].startswith("config.vendor_commission") for a in store.audit)


def test_unauthenticated_is_refused(api: TestClient, store: _Store) -> None:
    assert api.post(URL, json=_body()).status_code in (401, 403)
    assert store.overrides == []


def test_overlapping_override_is_rejected_with_409(
    api: TestClient, store: _Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    assert api.post(URL, headers=H, json=_body()).status_code == 201
    store.audit.clear()
    res = api.post(URL, headers=H, json=_body())
    assert res.status_code == 409
    assert len(store.overrides) == 1
    assert store.audit == []


def test_revoked_override_frees_the_period_and_is_audited(
    api: TestClient, store: _Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    oid = api.post(URL, headers=H, json=_body()).json()["id"]
    res = api.post(f"{URL}/{oid}/revoke", headers=H)
    assert res.status_code == 200
    assert store.overrides[0]["revoked_by"] == USER_ID
    assert store.audit[-1]["action"] == "config.vendor_commission_override.revoke"
    assert api.post(f"{URL}/{oid}/revoke", headers=H).status_code == 409
    assert api.post(URL, headers=H, json=_body()).status_code == 201


@pytest.mark.parametrize(
    "override",
    [
        {"rate_bps": 2500},
        {"rate_bps": -1},
        {"reason": "   "},
        {"ends_at": (datetime.now(UTC) - timedelta(days=1)).isoformat()},
        {
            "starts_at": (datetime.now(UTC) + timedelta(days=90)).isoformat(),
            "ends_at": (datetime.now(UTC) + timedelta(days=30)).isoformat(),
        },
    ],
    ids=["too-high", "negative", "blank-reason", "ends-in-past", "ends-before-start"],
)
def test_invalid_input_is_rejected(
    api: TestClient, store: _Store, monkeypatch: pytest.MonkeyPatch, override: dict[str, Any]
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    assert api.post(URL, headers=H, json=_body(**override)).status_code == 422
    assert store.overrides == []
    assert store.audit == []


def test_founding_override_is_pending_until_first_live_listing(
    api: TestClient, store: _Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    body = {"vendor_id": VENDOR, "rate_bps": 0, "duration_days": 60, "reason": "Founding vendor"}
    res = api.post(URL, headers=H, json=body)
    assert res.status_code == 201, res.text
    out = res.json()
    # No dates are chosen by the admin: the DB trigger starts the 60 days at the first live listing.
    assert out["anchor"] == "first_live_listing"
    assert out["duration_days"] == 60
    assert out["starts_at"] is None and out["ends_at"] is None
    assert store.audit[-1]["action"] == "config.vendor_commission_override.create"
    # A pending row must not discount anything yet.
    pending = [{**store.overrides[0], "id": "p", "vendor_id": VENDOR}]
    assert resolve_active_overrides(pending, now=NOW) == {}
    # A second founding row for the same vendor is refused.
    assert api.post(URL, headers=H, json=body).status_code == 409
    assert len(store.overrides) == 1


@pytest.mark.parametrize(
    "extra",
    [
        {},  # neither duration_days nor ends_at
        {"duration_days": 60, "ends_at": (datetime.now(UTC) + timedelta(days=5)).isoformat()},
        {"duration_days": 60, "starts_at": datetime.now(UTC).isoformat()},
        {"duration_days": 0},
        {"duration_days": 400},
    ],
    ids=["neither", "both", "founding-with-start", "zero-days", "too-long"],
)
def test_founding_or_fixed_input_must_be_unambiguous(
    api: TestClient, store: _Store, monkeypatch: pytest.MonkeyPatch, extra: dict[str, Any]
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    body = {"vendor_id": VENDOR, "rate_bps": 0, "reason": "Founding vendor", **extra}
    assert api.post(URL, headers=H, json=body).status_code == 422
    assert store.overrides == []
    assert store.audit == []


def test_fixed_window_over_pending_founding_row_is_409(
    api: TestClient, store: _Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    founding = {"vendor_id": VENDOR, "rate_bps": 0, "duration_days": 60, "reason": "Founding"}
    assert api.post(URL, headers=H, json=founding).status_code == 201
    store.audit.clear()
    assert api.post(URL, headers=H, json=_body()).status_code == 409
    assert len(store.overrides) == 1 and store.audit == []


def test_fixed_window_longer_than_a_year_is_rejected(
    api: TestClient, store: _Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    ends = (datetime.now(UTC) + timedelta(days=400)).isoformat()
    assert api.post(URL, headers=H, json=_body(ends_at=ends)).status_code == 422
    assert store.overrides == []


def test_db_cap_error_maps_to_409_without_audit(
    api: TestClient, store: _Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})

    def boom(self: Any, payload: dict[str, Any]) -> Any:
        raise RuntimeError("founding vendor cap reached (20)")

    monkeypatch.setattr(_Query, "insert", boom)
    body = {"vendor_id": VENDOR, "rate_bps": 0, "duration_days": 60, "reason": "Founding"}
    res = api.post(URL, headers=H, json=body)
    assert res.status_code == 409
    assert "cap" in res.text.lower()
    assert store.audit == []


def test_window_after_activation_runs_sixty_days_from_first_listing() -> None:
    first_live = NOW
    row = {
        "id": "f",
        "vendor_id": VENDOR,
        "rate_bps": 0,
        "starts_at": first_live.isoformat(),
        "ends_at": (first_live + timedelta(days=60)).isoformat(),
        "revoked_at": None,
    }
    assert resolve_active_overrides([row], now=first_live + timedelta(days=59))[VENDOR][0] == 0
    assert resolve_active_overrides([row], now=first_live + timedelta(days=60)) == {}


def test_unknown_vendor_is_404(
    api: TestClient, store: _Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    res = api.post(URL, headers=H, json=_body(vendor_id=OTHER_VENDOR))
    assert res.status_code == 404
    assert store.overrides == []
