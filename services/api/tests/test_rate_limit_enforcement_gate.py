"""Every mutating route must reach the limiter, not just declare a policy (#1195).

``assert_all_mutating_routes_covered`` proves a route has a ``POLICIES`` entry. It
cannot tell whether anything ever reads that entry. This gate closes the gap: each
non-exempt mutating route either

* mounts ``enforce_registered_policy`` somewhere in its dependency tree, or
* reaches the ``bump_rate_counter`` primitive from its own handler (or one of its
  dependencies), found by following the functions they reference, or
* sits on the short, named allowlist below with a reason.

Pure unit test: no DB, no network. The limiter is patched where it is called.
"""

from __future__ import annotations

import inspect
from collections.abc import Iterator
from types import CodeType, FunctionType
from typing import Any

import pytest
from app.core import ratelimit_policies
from app.core.ratelimit import bump_rate_counter
from app.core.ratelimit_policies import (
    EXEMPT_ROUTE_IDS,
    MUTATING_METHODS,
    POLICIES,
    enforce_registered_policy,
    route_id,
)
from app.main import create_app
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

_ID = "22222222-2222-4222-8222-222222222222"

# Machine-to-machine ticks behind the internal shared secret. The declared
# INTERNAL_CRON ceiling is documentation there, not a control.
INTERNAL_PREFIX = "/internal/"

# Named gaps. Add a line only with a reason; a stale line fails the test below.
ALLOWED_WITHOUT_LIMITER: dict[str, str] = {
    "POST /organiser/advance/undertaking": "payout-adjacent router, handled separately",
    "POST /tickets/checkout": "starts a payment, handled separately",
}

# Routes that declared a policy without enforcing it before #1195.
NEWLY_ENFORCED: list[tuple[str, str, str]] = [
    ("POST", "/vendor/listings", "POST /vendor/listings"),
    (
        "PUT",
        f"/vendor/listings/{_ID}/variants",
        "PUT /vendor/listings/{listing_id}/variants",
    ),
    ("PATCH", "/vendor/profile", "PATCH /vendor/profile"),
    ("POST", "/vendor/ai-assist/suggest", "POST /vendor/ai-assist/suggest"),
    (
        "POST",
        f"/vendor/ai-assist/suggestions/{_ID}/decision",
        "POST /vendor/ai-assist/suggestions/{suggestion_id}/decision",
    ),
    ("POST", "/vendor/ai-media/photo-listing", "POST /vendor/ai-media/photo-listing"),
    ("POST", "/vendor/ai-media/illustration", "POST /vendor/ai-media/illustration"),
    (
        "POST",
        f"/vendor/ai-media/illustration/{_ID}/accept",
        "POST /vendor/ai-media/illustration/{suggestion_id}/accept",
    ),
    ("POST", "/beta/invites", "POST /beta/invites"),
    (
        "PATCH",
        f"/vendor/intake/sessions/{_ID}/draft",
        "PATCH /vendor/intake/sessions/{session_id}/draft",
    ),
    (
        "POST",
        f"/vendor/intake/sessions/{_ID}/submit",
        "POST /vendor/intake/sessions/{session_id}/submit",
    ),
    ("POST", "/webhooks/cloudinary", "POST /webhooks/cloudinary"),
    ("POST", "/webhooks/waha-intake", "POST /webhooks/waha-intake"),
]


def _iter_routes(app: Any) -> Iterator[Any]:
    for route in app.routes:
        contexts = getattr(route, "effective_route_contexts", None)
        if callable(contexts):
            yield from contexts()
        else:
            yield route


def _dependency_calls(dependant: Any) -> set[Any]:
    calls: set[Any] = set()
    for sub in dependant.dependencies:
        calls.add(sub.call)
        calls |= _dependency_calls(sub)
    return calls


def _code_names(code: CodeType) -> set[str]:
    names = set(code.co_names)
    for const in code.co_consts:
        if isinstance(const, CodeType):
            names |= _code_names(const)
    return names


def _reaches_limiter(func: Any, seen: set[Any] | None = None) -> bool:
    """Follow the ``app.*`` functions ``func`` references until the primitive."""
    seen = set() if seen is None else seen
    func = inspect.unwrap(func) if callable(func) else func
    if func is bump_rate_counter:
        return True
    if not isinstance(func, FunctionType) or func in seen:
        return False
    if not func.__module__.startswith("app."):
        return False
    seen.add(func)
    return any(
        _reaches_limiter(func.__globals__.get(name), seen) for name in _code_names(func.__code__)
    )


def _unenforced(app: Any) -> set[str]:
    out: set[str] = set()
    for route in _iter_routes(app):
        methods = (getattr(route, "methods", None) or set()) & MUTATING_METHODS
        if not methods:
            continue
        calls = _dependency_calls(route.dependant)
        if enforce_registered_policy in calls:
            continue
        if _reaches_limiter(route.endpoint) or any(_reaches_limiter(c) for c in calls):
            continue
        out |= {route_id(method, route.path) for method in methods}
    return out


@pytest.fixture(scope="module")
def app() -> Any:
    return create_app()


def test_every_mutating_route_reaches_the_limiter(app: Any) -> None:
    gaps = {
        rid
        for rid in _unenforced(app)
        if rid not in EXEMPT_ROUTE_IDS and not rid.split(" ", 1)[1].startswith(INTERNAL_PREFIX)
    }
    missing = sorted(gaps - set(ALLOWED_WITHOUT_LIMITER))
    assert missing == [], f"routes that declare a limit but never apply it: {missing}"


def test_allowlist_has_no_stale_entries(app: Any) -> None:
    stale = sorted(set(ALLOWED_WITHOUT_LIMITER) - _unenforced(app))
    assert stale == [], f"now enforced or gone, remove from the allowlist: {stale}"


def test_gate_catches_a_declared_but_unenforced_route() -> None:
    synthetic = FastAPI()
    router = APIRouter()

    @router.post("/synthetic/declared-only")
    async def declared_only() -> dict[str, str]:  # pragma: no cover - never called
        return {"ok": "1"}

    synthetic.include_router(router)
    assert _unenforced(synthetic) == {"POST /synthetic/declared-only"}


@pytest.mark.parametrize(("method", "path", "rid"), NEWLY_ENFORCED)
def test_route_returns_429_when_limiter_denies(
    app: Any, monkeypatch: pytest.MonkeyPatch, method: str, path: str, rid: str
) -> None:
    seen: list[tuple[str, str, int, Any]] = []

    def deny(*, scope: str, key: str, window: Any, limit: int) -> tuple[bool, int]:
        seen.append((scope, key, limit, window))
        return False, 30

    monkeypatch.setattr(ratelimit_policies, "bump_rate_counter", deny)
    client = TestClient(app, raise_server_exceptions=False)
    response = client.request(method, path, json={})

    assert response.status_code == 429, (rid, response.status_code, response.text[:200])
    policy = POLICIES[rid]
    scope, key, limit, window = seen[0]
    assert (scope, limit, window) == (policy.scope, policy.limit, policy.window)
    assert key.startswith(f"{rid}|")
