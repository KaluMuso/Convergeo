"""Security review 5 Dec 2026: money routes must ENFORCE their declared rate limit.

The startup gate (``assert_all_mutating_routes_covered``) only proves a route has a
``POLICIES`` entry. A router that neither bumps inline nor mounts
``enforce_registered_policy`` was declared-but-unthrottled. These money routes were
in that state; this pins the enforcement. Also pins that the admin refund handler is
reachable only under ``/admin`` (the bare ``/refunds/execute`` mount let a moderator,
who lacks ``finance.operate``, execute refunds).

Pure unit test: no DB, no network. The limiter is patched to deny, so the router
dependency must answer 429 before any handler, auth or database work runs.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from app.core import ratelimit_policies
from app.core.ratelimit_policies import POLICIES, enforce_registered_policy
from app.main import create_app
from fastapi.testclient import TestClient

_SESSION = "11111111-1111-4111-8111-111111111111"
_ID = "22222222-2222-4222-8222-222222222222"

# (method, concrete path, policy route id)
MONEY_ROUTES: list[tuple[str, str, str]] = [
    ("POST", "/orders", "POST /orders"),
    ("POST", "/checkout/steps/payment", "POST /checkout/steps/payment"),
    ("POST", "/payments/card/session", "POST /payments/card/session"),
    ("POST", f"/payments/card/{_ID}/verify", "POST /payments/card/{payment_id}/verify"),
    (
        "POST",
        f"/account/orders/{_ID}/door-payment",
        "POST /account/orders/{order_id}/door-payment",
    ),
    (
        "POST",
        f"/account/orders/{_ID}/door-payment/poll",
        "POST /account/orders/{order_id}/door-payment/poll",
    ),
    (
        "POST",
        f"/vendor/orders/{_ID}/cod/confirm-collection",
        "POST /vendor/orders/{order_id}/cod/confirm-collection",
    ),
    (
        "POST",
        f"/vendor/orders/{_ID}/cod/refuse-collection",
        "POST /vendor/orders/{order_id}/cod/refuse-collection",
    ),
    (
        "POST",
        f"/admin/orders/{_ID}/cod/confirm-collection",
        "POST /admin/orders/{order_id}/cod/confirm-collection",
    ),
    (
        "POST",
        f"/admin/orders/{_ID}/cod/refuse-collection",
        "POST /admin/orders/{order_id}/cod/refuse-collection",
    ),
]


def _dependency_calls(dependant: Any) -> set[Any]:
    calls: set[Any] = set()
    for sub in dependant.dependencies:
        calls.add(sub.call)
        calls |= _dependency_calls(sub)
    return calls


def _iter_routes(app: Any) -> list[Any]:
    out: list[Any] = []
    for route in app.routes:
        contexts = getattr(route, "effective_route_contexts", None)
        if callable(contexts):
            out.extend(contexts())
        else:
            out.append(route)
    return out


@pytest.fixture(scope="module")
def app() -> Any:
    return create_app()


@pytest.mark.parametrize(("method", "path", "rid"), MONEY_ROUTES)
def test_money_route_mounts_registered_policy(app: Any, method: str, path: str, rid: str) -> None:
    assert rid in POLICIES
    template = rid.split(" ", 1)[1]
    matches = [
        r
        for r in _iter_routes(app)
        if getattr(r, "path", None) == template and method in (getattr(r, "methods", None) or ())
    ]
    assert matches, f"route not mounted: {rid}"
    for route in matches:
        assert enforce_registered_policy in _dependency_calls(route.dependant), rid


@pytest.mark.parametrize(("method", "path", "rid"), MONEY_ROUTES)
def test_money_route_returns_429_when_limiter_denies(
    app: Any, monkeypatch: pytest.MonkeyPatch, method: str, path: str, rid: str
) -> None:
    seen: list[tuple[str, str, int, timedelta]] = []

    def deny(*, scope: str, key: str, window: timedelta, limit: int) -> tuple[bool, int]:
        seen.append((scope, key, limit, window))
        return False, 30

    monkeypatch.setattr(ratelimit_policies, "bump_rate_counter", deny)
    client = TestClient(app, raise_server_exceptions=False)
    response = client.request(method, path, json={"session_id": _SESSION})

    assert response.status_code == 429, (rid, response.status_code, response.text[:200])
    assert seen, rid
    policy = POLICIES[rid]
    scope, key, limit, window = seen[0]
    assert (scope, limit, window) == (policy.scope, policy.limit, policy.window)
    # Bucket is per route id (never shared with another money route).
    assert key.startswith(f"{rid}|")


def test_bare_refunds_execute_is_not_mounted(app: Any) -> None:
    """Only /admin/refunds/execute (require_admin_scope -> finance.operate) may exist."""
    paths = {getattr(r, "path", None) for r in _iter_routes(app)}
    assert "/refunds/execute" not in paths
    # The gated admin route is still mounted (reviewer nit on #1197).
    assert "/admin/refunds/execute" in paths
    client = TestClient(app, raise_server_exceptions=False)
    assert client.post("/refunds/execute", json={}).status_code == 404
