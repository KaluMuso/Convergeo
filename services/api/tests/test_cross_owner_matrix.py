"""HTTP cross-owner matrix for id-bearing authenticated routes.

Complements ``test_authz_matrix`` (auth guard) and ``tests/rls`` (row ownership):
for every customer/vendor-authenticated route whose path carries an ``{id}`` (or
slug) parameter, a *second* user with the same role class must receive **403 or
404** when targeting owner-A resource ids — never **200** — and mutating verbs
must not change store state on denial.

Routes are enumerated from the live FastAPI app via the same classifier as
``test_authz_matrix``. Intentionally cross-user routes (follow, like, etc.) live
in ``INTENTIONALLY_SHARED_ROUTES``. Known app gaps use ``pytest.xfail(strict=True)``
(see PR body list; issues filed separately).
"""

from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.main import create_app
from app.supabase_client import get_supabase_service_client
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.test_authz_matrix import (
    PERSONA_OWNER_ID,
    PERSONA_ROLES,
    ROUTES,
    AuthClass,
    Persona,
    RouteEntry,
    expected_outcome,
)

# Stable ids substituted into path templates (owner-A side of the probe).
_RESOURCE_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
_OWNER_A_CUSTOMER = PERSONA_OWNER_ID[Persona.CUSTOMER]
_OWNER_A_VENDOR_USER = PERSONA_OWNER_ID[Persona.VENDOR]
_SLUG = "owner-a-resource"

# Another user may legitimately act on a foreign id (engagement / graph), not IDOR.
INTENTIONALLY_SHARED_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("POST", "/clips/{clip_id}/comments"),
        ("POST", "/clips/{clip_id}/like"),
        ("POST", "/clips/{clip_id}/view"),
        ("POST", "/contacts/{user_id}/block"),
        ("POST", "/contacts/{user_id}/report"),
        ("PUT", "/vendors/{vendor_id}/follow"),
        ("DELETE", "/vendors/{vendor_id}/follow"),
    }
)

# Strict xfail keeps CI green until harness fidelity or app deny path improves (see PR body).
# ruff: noqa: E501
XFAIL_STRICT: dict[tuple[str, str], str] = {
    ("DELETE", "/account/addresses/{address_id}"): "harness: handler uses direct DB/HTTP client",
    ("DELETE", "/cart/tickets/{line_id}"): "harness: handler uses direct DB/HTTP client",
    ("DELETE", "/clips/{clip_id}/like"): "state: denial path mutated store",
    ("DELETE", "/contacts/{user_id}"): "state: denial path mutated store",
    ("DELETE", "/me/listing-alerts/{alert_id}"): "harness: handler uses direct DB/HTTP client",
    ("DELETE", "/me/saved-searches/{search_id}"): "harness: handler uses direct DB/HTTP client",
    (
        "DELETE",
        "/vendor/businesses/{business_id}/staff/{staff_id}",
    ): "harness: handler uses direct DB/HTTP client",
    ("DELETE", "/vendor/offers/{offer_id}"): "state: denial path mutated store",
    (
        "DELETE",
        "/vendor/services/{service_id}/packages/{package_id}",
    ): "harness: handler uses direct DB/HTTP client",
    ("GET", "/account/addresses/{address_id}"): "harness: handler uses direct DB/HTTP client",
    ("GET", "/account/orders/{order_id}/delivery"): "harness: handler uses direct DB/HTTP client",
    ("GET", "/account/orders/{order_id}/door-payment"): "harness: handler uses direct DB/HTTP client",
    ("GET", "/account/tickets/{ticket_id}"): "harness: handler uses direct DB/HTTP client",
    (
        "GET",
        "/account/tickets/{ticket_id}/cancel-policy",
    ): "harness: handler uses direct DB/HTTP client",
    ("GET", "/account/tickets/{ticket_id}/horizon"): "harness: handler uses direct DB/HTTP client",
    ("GET", "/chats/{thread_id}/messages"): "state: denial path mutated store",
    ("GET", "/checkout/groups/{group_id}"): "harness: handler uses direct DB/HTTP client",
    ("GET", "/checkout/session/{session_id}"): "state: denial path mutated store",
    ("GET", "/disputes/orders/{order_id}"): "harness: handler uses direct DB/HTTP client",
    ("GET", "/disputes/{dispute_id}"): "harness: handler uses direct DB/HTTP client",
    ("GET", "/enquiries/{thread_id}/messages"): "state: denial path mutated store",
    ("GET", "/jobs/{job_id}"): "state: denial path mutated store",
    ("GET", "/jobs/{job_id}/quotes"): "state: denial path mutated store",
    ("GET", "/payments/card/{payment_id}/session"): "harness: conflict before owner denial",
    ("GET", "/people/{handle}"): "state: denial path mutated store",
    ("GET", "/rfq/{thread_id}"): "state: denial path mutated store",
    ("GET", "/rfq/{thread_id}/messages"): "state: denial path mutated store",
    ("GET", "/service-reviews/eligibility/{job_id}"): "state: denial path mutated store",
    ("GET", "/vendor/businesses/{business_id}/staff"): "state: denial path mutated store",
    (
        "GET",
        "/vendor/event-collaboration/requests/{request_id}",
    ): "state: denial path mutated store",
    (
        "GET",
        "/vendor/listings/canonical/{product_id}",
    ): "harness: handler uses direct DB/HTTP client",
    ("GET", "/vendor/offers/{offer_id}"): "state: denial path mutated store",
    ("GET", "/vendor/orders/{order_id}/delivery"): "harness: handler uses direct DB/HTTP client",
    (
        "PATCH",
        "/account/addresses/{address_id}",
    ): "harness: validation before owner check (empty body)",
    ("PATCH", "/me/saved-searches/{search_id}"): "harness: handler uses direct DB/HTTP client",
    (
        "PATCH",
        "/vendor/businesses/{business_id}",
    ): "harness: validation before owner check (empty body)",
    ("PATCH", "/vendor/coupons/{coupon_id}"): "harness: validation before owner check (empty body)",
    (
        "PATCH",
        "/vendor/event-collaboration/requests/{request_id}",
    ): "state: denial path mutated store",
    ("PATCH", "/vendor/offers/{offer_id}"): "harness: validation before owner check (empty body)",
    ("POST", "/account/orders/{order_id}/door-payment"): "harness: handler uses direct DB/HTTP client",
    (
        "POST",
        "/account/orders/{order_id}/door-payment/poll",
    ): "harness: handler uses direct DB/HTTP client",
    ("POST", "/account/tickets/{ticket_id}/cancel"): "harness: handler uses direct DB/HTTP client",
    (
        "POST",
        "/account/tickets/{ticket_id}/reschedule-opt-out",
    ): "harness: handler uses direct DB/HTTP client",
    ("POST", "/chats/{thread_id}/messages"): "harness: validation before owner check (empty body)",
    ("POST", "/clips/{clip_id}/report"): "harness: validation before owner check (empty body)",
    ("POST", "/contacts/requests/{request_id}/accept"): "state: denial path mutated store",
    ("POST", "/contacts/requests/{request_id}/ignore"): "state: denial path mutated store",
    (
        "POST",
        "/disputes/vendor/orders/{order_id}/evidence/sign",
    ): "harness: validation before owner check (empty body)",
    ("POST", "/disputes/{dispute_id}/respond"): "harness: validation before owner check (empty body)",
    ("POST", "/enquiries/{thread_id}/close"): "harness: handler uses direct DB/HTTP client",
    ("POST", "/enquiries/{thread_id}/messages"): "harness: validation before owner check (empty body)",
    ("POST", "/jobs/{job_id}/cancel"): "harness: handler uses direct DB/HTTP client",
    ("POST", "/jobs/{job_id}/complete"): "harness: handler uses direct DB/HTTP client",
    ("POST", "/jobs/{job_id}/confirm"): "harness: handler uses direct DB/HTTP client",
    ("POST", "/jobs/{job_id}/quotes"): "harness: validation before owner check (empty body)",
    ("POST", "/jobs/{job_id}/quotes/{quote_id}/accept"): "state: denial path mutated store",
    ("POST", "/me/free-bookings/{booking_id}/cancel"): "harness: handler uses direct DB/HTTP client",
    (
        "POST",
        "/me/notifications/{notification_id}/read",
    ): "harness: handler uses direct DB/HTTP client",
    ("POST", "/orders/{order_id}/evidence/sign"): "harness: validation before owner check (empty body)",
    ("POST", "/orders/{order_id}/report-problem"): "harness: validation before owner check (empty body)",
    ("POST", "/organiser/events/{event_id}/affiliates"): "harness: validation before owner check (empty body)",
    ("POST", "/organiser/events/{event_id}/promos"): "harness: validation before owner check (empty body)",
    ("POST", "/organiser/events/{event_id}/team"): "harness: validation before owner check (empty body)",
    (
        "POST",
        "/organiser/events/{event_id}/ticket-types",
    ): "harness: validation before owner check (empty body)",
    ("POST", "/payments/card/{payment_id}/verify"): "harness: conflict before owner denial",
    ("POST", "/products/{slug}/questions"): "harness: validation before owner check (empty body)",
    ("POST", "/qa/{kind}/{item_id}/flag"): "harness: validation before owner check (empty body)",
    ("POST", "/questions/{question_id}/answers"): "harness: validation before owner check (empty body)",
    ("POST", "/quotes/{quote_id}/decline"): "harness: handler uses direct DB/HTTP client",
    ("POST", "/quotes/{quote_id}/withdraw"): "harness: handler uses direct DB/HTTP client",
    ("POST", "/returns/{return_id}/respond"): "harness: validation before owner check (empty body)",
    ("POST", "/reviews/{review_id}/reply"): "harness: validation before owner check (empty body)",
    ("POST", "/rfq/{thread_id}/messages"): "harness: validation before owner check (empty body)",
    ("POST", "/rfq/{thread_id}/quote"): "harness: validation before owner check (empty body)",
    ("POST", "/rfq/{thread_id}/reject"): "state: denial path mutated store",
    (
        "POST",
        "/service-reviews/{review_id}/reply",
    ): "harness: validation before owner check (empty body)",
    ("POST", "/services/{service_id}/book"): "harness: validation before owner check (empty body)",
    (
        "POST",
        "/services/{service_id}/request-free",
    ): "harness: validation before owner check (empty body)",
    ("POST", "/tickets/transfers/{transfer_id}/cancel"): "harness: handler uses direct DB/HTTP client",
    ("POST", "/tickets/transfers/{transfer_id}/claim"): "harness: handler uses direct DB/HTTP client",
    ("POST", "/tickets/{ticket_id}/transfer"): "harness: validation before owner check (empty body)",
    (
        "POST",
        "/vendor/ai-assist/suggestions/{suggestion_id}/decision",
    ): "harness: validation before owner check (empty body)",
    (
        "POST",
        "/vendor/businesses/{business_id}/branches",
    ): "harness: validation before owner check (empty body)",
    (
        "POST",
        "/vendor/businesses/{business_id}/branches/{branch_id}/submit",
    ): "harness: handler uses direct DB/HTTP client",
    (
        "POST",
        "/vendor/businesses/{business_id}/evidence/sign",
    ): "harness: validation before owner check (empty body)",
    ("POST", "/vendor/businesses/{business_id}/staff"): "harness: validation before owner check (empty body)",
    (
        "POST",
        "/vendor/event-collaboration/requests/{request_id}/approve",
    ): "state: denial path mutated store",
    (
        "POST",
        "/vendor/event-collaboration/requests/{request_id}/decline",
    ): "harness: validation before owner check (empty body)",
    (
        "POST",
        "/vendor/event-collaboration/requests/{request_id}/publish",
    ): "state: denial path mutated store",
    (
        "POST",
        "/vendor/event-collaboration/requests/{request_id}/request-changes",
    ): "harness: validation before owner check (empty body)",
    (
        "POST",
        "/vendor/event-collaboration/requests/{request_id}/submit",
    ): "state: denial path mutated store",
    ("POST", "/vendor/extras/requests/{request_id}/accept"): "harness: handler uses direct DB/HTTP client",
    ("POST", "/vendor/extras/requests/{request_id}/cancel"): "harness: handler uses direct DB/HTTP client",
    ("POST", "/vendor/free-bookings/{booking_id}/accept"): "harness: handler uses direct DB/HTTP client",
    ("POST", "/vendor/free-bookings/{booking_id}/decline"): "harness: handler uses direct DB/HTTP client",
    (
        "POST",
        "/vendor/intake/sessions/{session_id}/submit",
    ): "harness: validation before owner check (empty body)",
    ("POST", "/vendor/listings/{listing_id}/images"): "harness: validation before owner check (empty body)",
    ("POST", "/vendor/orders/{order_id}/reject"): "harness: validation before owner check (empty body)",
    ("POST", "/vendor/orders/{order_id}/ship"): "harness: validation before owner check (empty body)",
    ("POST", "/vendor/services/{service_id}/packages"): "harness: validation before owner check (empty body)",
    (
        "POST",
        "/vendor/services/{service_id}/packages/reorder",
    ): "harness: validation before owner check (empty body)",
    (
        "POST",
        "/vendor/services/{service_id}/packages/{package_id}/archive",
    ): "harness: handler uses direct DB/HTTP client",
    (
        "POST",
        "/vendor/sourcing/import-requests/{request_id}/cancel",
    ): "harness: handler uses direct DB/HTTP client",
    (
        "PUT",
        "/vendor/businesses/{business_id}/branches/{branch_id}/evidence",
    ): "harness: validation before owner check (empty body)",
    ("PUT", "/vendor/collections/{collection_id}/items"): "harness: validation before owner check (empty body)",
    (
        "PUT",
        "/vendor/services/{service_id}/packages/{package_id}",
    ): "harness: validation before owner check (empty body)",
    (
        "PUT",
        "/vendor/sourcing/listings/{listing_id}/made-in-zambia",
    ): "harness: validation before owner check (empty body)",
}
# ruff: noqa: E501

_AUTHENTICATED = frozenset({AuthClass.AUTH_ANY, AuthClass.ROLE})


def _vendor_or_customer_persona(entry: RouteEntry) -> Persona:
    if expected_outcome(entry, Persona.VENDOR) == "allow":
        return Persona.VENDOR
    if expected_outcome(entry, Persona.CUSTOMER) == "allow":
        return Persona.CUSTOMER
    raise AssertionError(f"route has no vendor/customer allow persona: {entry.key}")


def _other_persona(primary: Persona) -> Persona:
    if primary is Persona.VENDOR:
        return Persona.OTHER_VENDOR
    if primary is Persona.CUSTOMER:
        return Persona.OTHER_CUSTOMER
    raise AssertionError(f"no other-owner persona for {primary!r}")


def _enumerate_cross_owner_routes() -> list[RouteEntry]:
    entries: list[RouteEntry] = []
    for entry in ROUTES:
        if entry.auth_class not in _AUTHENTICATED:
            continue
        if not entry.has_id_param:
            continue
        if entry.path.startswith("/admin/"):
            continue
        if entry.key in INTENTIONALLY_SHARED_ROUTES:
            continue
        try:
            _vendor_or_customer_persona(entry)
        except AssertionError:
            continue
        entries.append(entry)
    entries.sort(key=lambda e: (e.path, e.method))
    return entries


CROSS_OWNER_ROUTES: list[RouteEntry] = _enumerate_cross_owner_routes()


def _concrete_path(path: str) -> str:
    def repl(match: re.Match[str]) -> str:
        name = match.group(1).lower()
        if "slug" in name:
            return _SLUG
        if "umbrella" in name:
            return "products"
        return _RESOURCE_ID

    return re.sub(r"\{([^}]+)\}", repl, path)


@dataclass
class _MutationCounts:
    inserts: int = 0
    updates: int = 0
    deletes: int = 0

    def total(self) -> int:
        return self.inserts + self.updates + self.deletes


class _TrackingQuery:
    def __init__(self, table: _TrackingTable, filters: list[tuple[str, str, Any]]) -> None:
        self._table = table
        self._filters = list(filters)
        self._maybe_single = False
        self._pending: str | None = None
        self._payload: dict[str, Any] | list[dict[str, Any]] | None = None
        self._limit: int | None = None

    def select(self, columns: str, *, count: str | None = None) -> _TrackingQuery:
        _ = (columns, count)
        return self

    def eq(self, column: str, value: Any) -> _TrackingQuery:
        self._filters.append(("eq", column, value))
        return self

    def neq(self, column: str, value: Any) -> _TrackingQuery:
        self._filters.append(("neq", column, value))
        return self

    def in_(self, column: str, values: list[Any]) -> _TrackingQuery:
        self._filters.append(("in", column, values))
        return self

    def order(self, column: str, *, desc: bool = False) -> _TrackingQuery:
        _ = (column, desc)
        return self

    def limit(self, count: int) -> _TrackingQuery:
        self._limit = count
        return self

    def range(self, start: int, end: int) -> _TrackingQuery:
        _ = (start, end)
        return self

    def maybe_single(self) -> _TrackingQuery:
        self._maybe_single = True
        return self

    def single(self) -> _TrackingQuery:
        self._maybe_single = True
        return self

    def insert(self, payload: dict[str, Any] | list[dict[str, Any]]) -> _TrackingQuery:
        self._pending = "insert"
        self._payload = payload
        return self

    def update(self, payload: dict[str, Any]) -> _TrackingQuery:
        self._pending = "update"
        self._payload = payload
        return self

    def delete(self) -> _TrackingQuery:
        self._pending = "delete"
        return self

    def upsert(self, payload: dict[str, Any] | list[dict[str, Any]]) -> _TrackingQuery:
        self._pending = "upsert"
        self._payload = payload
        return self

    def execute(self) -> SimpleNamespace:
        if self._pending == "insert":
            self._table.counts.inserts += 1
            rows = self._payload if isinstance(self._payload, list) else [self._payload]
            assert isinstance(rows, list)
            for row in rows:
                if isinstance(row, dict):
                    self._table.rows.append(dict(row))
        elif self._pending == "update":
            self._table.counts.updates += 1
        elif self._pending == "delete":
            self._table.counts.deletes += 1
        elif self._pending == "upsert":
            self._table.counts.inserts += 1

        rows = self._filtered_rows()
        if self._limit is not None:
            rows = rows[: self._limit]
        if self._maybe_single:
            return SimpleNamespace(data=rows[0] if rows else None, count=len(rows))
        return SimpleNamespace(data=rows, count=len(rows))

    def _filtered_rows(self) -> list[dict[str, Any]]:
        rows = list(self._table.rows)
        for op, column, value in self._filters:
            if op == "eq":
                rows = [r for r in rows if r.get(column) == value]
            elif op == "neq":
                rows = [r for r in rows if r.get(column) != value]
            elif op == "in":
                values = set(value)
                rows = [r for r in rows if r.get(column) in values]
        return rows


class _TrackingTable:
    def __init__(self, rows: list[dict[str, Any]], counts: _MutationCounts) -> None:
        self.rows = rows
        self.counts = counts

    def select(self, columns: str, *, count: str | None = None) -> _TrackingQuery:
        return _TrackingQuery(self, []).select(columns, count=count)

    def insert(self, payload: dict[str, Any] | list[dict[str, Any]]) -> _TrackingQuery:
        return _TrackingQuery(self, []).insert(payload)

    def update(self, payload: dict[str, Any]) -> _TrackingQuery:
        return _TrackingQuery(self, []).update(payload)

    def delete(self) -> _TrackingQuery:
        return _TrackingQuery(self, []).delete()

    def upsert(self, payload: dict[str, Any] | list[dict[str, Any]]) -> _TrackingQuery:
        return _TrackingQuery(self, []).upsert(payload)


class _OwnerSeedStore:
    def __init__(self) -> None:
        self.counts = _MutationCounts()
        self._tables: dict[str, _TrackingTable] = {}
        self._seed()

    def _seed(self) -> None:
        rid = _RESOURCE_ID
        vendor_row = {
            "id": rid,
            "owner_user_id": _OWNER_A_VENDOR_USER,
            "status": "active",
            "slug": _SLUG,
            "display_name": "Matrix Vendor A",
        }
        order_row = {
            "id": rid,
            "customer_id": _OWNER_A_CUSTOMER,
            "vendor_id": rid,
            "status": "placed",
            "checkout_group_id": rid,
            "fulfilment": "delivery",
            "cod": False,
            "delivery_fee_ngwee": 0,
        }
        base_rows: dict[str, list[dict[str, Any]]] = {
            "vendors": [vendor_row],
            "orders": [order_row],
            "order_items": [
                {
                    "id": rid,
                    "order_id": rid,
                    "item_kind": "product",
                    "qty": 1,
                    "unit_price_ngwee": 1000,
                    "title_snapshot": "seed",
                }
            ],
            "payments": [{"id": rid, "checkout_group_id": rid, "status": "success"}],
            "listings": [
                {
                    "id": rid,
                    "vendor_id": rid,
                    "product_id": rid,
                    "status": "active",
                    "price_ngwee": 1000,
                }
            ],
            "products": [{"id": rid, "slug": _SLUG, "name": "Seed", "status": "active"}],
            "rfq_jobs": [{"id": rid, "customer_id": _OWNER_A_CUSTOMER, "status": "open"}],
            "service_jobs": [{"id": rid, "customer_id": _OWNER_A_CUSTOMER, "vendor_id": rid}],
            "disputes": [{"id": rid, "order_id": rid, "customer_id": _OWNER_A_CUSTOMER}],
            "returns": [{"id": rid, "order_id": rid, "customer_id": _OWNER_A_CUSTOMER}],
            "tickets": [{"id": rid, "order_id": rid, "customer_id": _OWNER_A_CUSTOMER}],
            "clips": [{"id": rid, "vendor_id": rid, "status": "published"}],
        }
        for name, rows in base_rows.items():
            self._tables[name] = _TrackingTable(deepcopy(rows), self.counts)

    def table(self, name: str) -> _TrackingTable:
        if name not in self._tables:
            self._tables[name] = _TrackingTable([], self.counts)
        return self._tables[name]

    def rpc(self, *_args: Any, **_kwargs: Any) -> _TrackingQuery:
        query = _TrackingQuery(_TrackingTable([], self.counts), [])
        query.execute = lambda: SimpleNamespace(data=None, count=0)  # type: ignore[method-assign]
        return query

    def snapshot_rows(self) -> dict[str, list[dict[str, Any]]]:
        return {name: deepcopy(t.rows) for name, t in self._tables.items()}

    def mutation_total(self) -> int:
        return self.counts.total()


def _wrap_store(store: _OwnerSeedStore) -> MagicMock:
    wrapper = MagicMock()
    wrapper.client = store
    return wrapper


def _matrix_params() -> list[Any]:
    params: list[Any] = []
    for entry in CROSS_OWNER_ROUTES:
        reason = XFAIL_STRICT.get(entry.key)
        mark = pytest.mark.xfail(strict=True, reason=reason) if reason else ()
        params.append(pytest.param(entry, id=f"{entry.method} {entry.path}", marks=mark))
    return params


@pytest.fixture
def app_instance() -> FastAPI:
    return create_app()


def test_cross_owner_routes_enumerated() -> None:
    """Trip-wire: matrix size tracks the ~199 id-bearing authenticated surface."""
    assert len(CROSS_OWNER_ROUTES) == 173


def test_shared_allowlist_subset_of_authenticated_id_routes() -> None:
    auth_id = {
        e.key
        for e in ROUTES
        if e.auth_class in _AUTHENTICATED and e.has_id_param and not e.path.startswith("/admin/")
    }
    unknown = sorted(INTENTIONALLY_SHARED_ROUTES - auth_id)
    assert not unknown, f"allowlist entries are not authenticated id routes: {unknown}"


@pytest.mark.parametrize("entry", _matrix_params())
def test_second_user_denied_without_state_change(
    app_instance: FastAPI,
    entry: RouteEntry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    primary = _vendor_or_customer_persona(entry)
    secondary = _other_persona(primary)

    store = _OwnerSeedStore()
    before_rows = store.snapshot_rows()
    before_mutations = store.mutation_total()

    service = _wrap_store(store)
    roles = PERSONA_ROLES[secondary]
    owner = PERSONA_OWNER_ID[secondary]

    def _user() -> CurrentUser:
        return CurrentUser(id=owner, roles=roles, token="cross-owner-matrix")

    app_instance.dependency_overrides[get_current_user] = _user
    app_instance.dependency_overrides[get_supabase_client] = lambda: service
    app_instance.dependency_overrides[get_supabase_service_client] = lambda: service
    monkeypatch.setattr("app.core.auth.get_supabase_service_client", lambda: service)

    try:
        with TestClient(app_instance, raise_server_exceptions=False) as client:
            body: dict[str, object] | None = (
                {} if entry.method in {"POST", "PATCH", "PUT"} else None
            )
            response = client.request(entry.method, _concrete_path(entry.path), json=body)
    finally:
        app_instance.dependency_overrides.clear()

    status = int(response.status_code)
    assert status != 200, (
        f"{entry.key}: second user ({secondary.value}) must not read owner-A ids (got 200)"
    )
    assert status in (403, 404), (
        f"{entry.key}: expected 403/404 for cross-owner probe, got {status}"
    )
    assert store.snapshot_rows() == before_rows, (
        f"{entry.key}: denial must not mutate seeded rows (got changes)"
    )
    assert store.mutation_total() == before_mutations, (
        f"{entry.key}: denial must not perform supabase writes "
        f"(before={before_mutations}, after={store.mutation_total()})"
    )


def test_matrix_summary(capsys: pytest.CaptureFixture[str]) -> None:
    with capsys.disabled():
        print("\n[cross-owner-matrix] routes probed =", len(CROSS_OWNER_ROUTES))
        shared = len(INTENTIONALLY_SHARED_ROUTES)
        print("[cross-owner-matrix] intentionally shared (excluded) =", shared)
        print("[cross-owner-matrix] strict xfails =", len(XFAIL_STRICT))