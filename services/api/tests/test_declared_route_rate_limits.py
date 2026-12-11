"""Security review 5 Dec 2026 (#1195): declared-but-unenforced vendor/webhook routes.

Six routers registered policies in :data:`POLICIES` but never mounted
``enforce_registered_policy``. This pins dependency wiring and a 429 when the
limiter denies — same harness as :mod:`test_money_route_rate_limits`.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from app.core import ratelimit_policies
from app.core.ratelimit_policies import POLICIES, enforce_registered_policy
from app.main import create_app
from fastapi.testclient import TestClient

_LISTING = "33333333-3333-4333-8333-333333333333"

# (method, concrete path, policy route id)
DECLARED_ROUTES: list[tuple[str, str, str]] = [
    ("POST", "/vendor/listings", "POST /vendor/listings"),
    (
        "PUT",
        f"/vendor/listings/{_LISTING}/variants",
        "PUT /vendor/listings/{listing_id}/variants",
    ),
    ("PATCH", "/vendor/profile", "PATCH /vendor/profile"),
    ("POST", "/organiser/advance/undertaking", "POST /organiser/advance/undertaking"),
    ("POST", "/webhooks/cloudinary", "POST /webhooks/cloudinary"),
    ("POST", "/webhooks/waha-intake", "POST /webhooks/waha-intake"),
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


@pytest.mark.parametrize(("method", "path", "rid"), DECLARED_ROUTES)
def test_declared_route_mounts_registered_policy(
    app: Any, method: str, path: str, rid: str
) -> None:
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


@pytest.mark.parametrize(("method", "path", "rid"), DECLARED_ROUTES)
def test_declared_route_returns_429_when_limiter_denies(
    app: Any, monkeypatch: pytest.MonkeyPatch, method: str, path: str, rid: str
) -> None:
    seen: list[tuple[str, str, int, timedelta]] = []

    def deny(*, scope: str, key: str, window: timedelta, limit: int) -> tuple[bool, int]:
        seen.append((scope, key, limit, window))
        return False, 30

    monkeypatch.setattr(ratelimit_policies, "bump_rate_counter", deny)
    client = TestClient(app, raise_server_exceptions=False)
    response = client.request(method, path, json={})

    assert response.status_code == 429, (rid, response.status_code, response.text[:200])
    assert seen, rid
    policy = POLICIES[rid]
    scope, key, limit, window = seen[0]
    assert (scope, limit, window) == (policy.scope, policy.limit, policy.window)
    assert key.startswith(f"{rid}|")