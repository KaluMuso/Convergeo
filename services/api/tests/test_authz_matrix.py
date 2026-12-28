"""Route x role authorization matrix — the API-layer authz enforcement backbone.

Complements the DB-layer RLS isolation matrix (``tests/rls/test_matrix.py``): that
proves row ownership at the database; this proves the FastAPI authz *guard* layer
(authentication requirement + role gating) for every route x persona, and that no
new route slips in unauthenticated by accident.

Design — isolation-clean / no-DB (runs under the plain ``python`` CI job):
  * Every route is enumerated from the live app and classified into an auth class.
  * ALLOW cells are asserted structurally (the route's dependency guard requires
    exactly that auth class / role), so no request handler ever executes.
  * DENY cells are asserted with live requests that short-circuit *inside* the auth
    guard (missing bearer -> 401; wrong role -> 403; missing internal token -> 401;
    unsigned webhook -> >=400). WAHA's deliberate rejection audit uses a scoped
    service-client test double; the suite needs no Postgres or outbound network.
  * Any route that is dependency-public but not in the explicit PUBLIC/SIGNED
    registry fails the coverage test — this is the trip-wire that catches a new
    business route accidentally shipped without an authz guard (OWASP A01).

IDOR: authenticated cross-owner isolation (another owner's id -> 403/404, never 200)
is enforced by RLS and proven at the DB layer by ``tests/rls`` and live by
``scripts/security/pentest-lite.sh``. Here we assert the *necessary* API-boundary
condition: every id-bearing protected route denies anon (401) and cross-role (403),
so no object reference is reachable without first passing ownership-scoped RLS.
"""

from __future__ import annotations

import re
from collections.abc import Generator
from dataclasses import dataclass
from enum import StrEnum
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from app.core.auth import CurrentUser, get_current_user, require_admin_scope
from app.deps import get_supabase_client
from app.main import create_app
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

# ---------------------------------------------------------------------------
# Personas (mirror the RLS isolation matrix persona set)
# ---------------------------------------------------------------------------


class Persona(StrEnum):
    ANON = "anon"
    CUSTOMER = "customer"
    OTHER_CUSTOMER = "other-customer"
    VENDOR = "vendor"
    OTHER_VENDOR = "other-vendor"
    ADMIN = "admin"
    MODERATOR = "moderator"
    SUPERADMIN = "superadmin"


# Role set each persona authenticates with (OTHER_* differ only by owner id, which
# matters for IDOR — enforced by RLS, not by the role guard).
PERSONA_ROLES: dict[Persona, frozenset[str]] = {
    Persona.ANON: frozenset(),
    Persona.CUSTOMER: frozenset({"customer"}),
    Persona.OTHER_CUSTOMER: frozenset({"customer"}),
    Persona.VENDOR: frozenset({"vendor"}),
    Persona.OTHER_VENDOR: frozenset({"vendor"}),
    Persona.ADMIN: frozenset({"admin"}),
    Persona.MODERATOR: frozenset({"moderator"}),
    Persona.SUPERADMIN: frozenset({"superadmin"}),
}

PERSONA_OWNER_ID: dict[Persona, str] = {
    Persona.ANON: "",
    Persona.CUSTOMER: "00000000-0000-0000-0000-0000000c0001",
    Persona.OTHER_CUSTOMER: "00000000-0000-0000-0000-0000000c0002",
    Persona.VENDOR: "00000000-0000-0000-0000-0000000e0001",
    Persona.OTHER_VENDOR: "00000000-0000-0000-0000-0000000e0002",
    Persona.ADMIN: "00000000-0000-0000-0000-0000000a0001",
    Persona.MODERATOR: "00000000-0000-0000-0000-0000000d0001",
    Persona.SUPERADMIN: "00000000-0000-0000-0000-0000000b0001",
}

ALL_PERSONAS = list(Persona)

Outcome = str  # "allow" | "deny"


class AuthClass(StrEnum):
    PUBLIC_OPEN = "public-open"  # truly unauthenticated by design (discovery/commerce)
    SIGNED_LINK = "signed-link"  # HMAC token in query (invoice download)
    INTERNAL_TOKEN = "internal-token"  # shared X-Internal-Token, machine-to-machine
    WEBHOOK_SIGNED = "webhook-signed"  # provider signature / verify token
    AUTH_ANY = "auth-any"  # any authenticated user
    ROLE = "role"  # require_role(...) gated


# ---------------------------------------------------------------------------
# Explicit registry of intentionally-unauthenticated routes.
# A dependency-public route absent from here fails the coverage trip-wire.
# ---------------------------------------------------------------------------

PUBLIC_OPEN_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        # Public browser telemetry beacon (navigator.sendBeacon). Unauthenticated by
        # design; IP rate-limited, batch-capped, and server-side anonymized. An optional
        # bearer token only ADDS user_id attribution (resolved inside the handler, not a
        # dependency guard), so the route is dependency-public.
        ("POST", "/analytics/collect"),
        ("POST", "/telemetry/frontend-errors"),
        ("POST", "/telemetry/views"),
        ("POST", "/ask"),
        # Read-only remaining-quota lookup; optional bearer only selects the tier.
        ("GET", "/ask/quota"),
        ("POST", "/auth/guard/otp-quota"),
        # M16-P09 beta gate: pre-login invite gate + feedback. redeem/gate are
        # inherently pre-auth; feedback is optional-auth (attaches user_id if a
        # valid token is present) — all IP rate-limited. Admin invite routes
        # (/beta/invites) are role-guarded and classified automatically.
        ("GET", "/beta/gate"),
        ("POST", "/beta/redeem"),
        ("POST", "/beta/feedback"),
        ("GET", "/cart"),
        ("POST", "/cart/items"),
        ("DELETE", "/cart/items/{listing_id}"),
        ("PATCH", "/cart/items/{listing_id}"),
        # Guest-cookie + optional bearer cart owner resolution (same as other /cart/*).
        ("POST", "/cart/items/{listing_id}/save-for-later"),
        ("POST", "/cart/revalidate"),
        # Guest-cookie owner resolution at the dependency; handler rejects guests
        # (401) because accepting a quoted RFQ requires a signed-in customer.
        ("POST", "/cart/rfq/{rfq_id}/accept"),
        # Same guest-cookie owner dependency; the handler 401s guests and only reads
        # the caller's OWN delivered/completed orders (foreign ids answer 404).
        ("POST", "/cart/reorder/{order_id}"),
        # Public offer badges / listing offers (W8): read-only, flag-gated, IP rate-limited.
        ("GET", "/offers/badges"),
        ("GET", "/offers/listing/{listing_id}"),
        ("GET", "/catalog/listings"),
        ("GET", "/catalog/listings/{listing_id}"),
        ("GET", "/categories"),
        ("GET", "/categories/events"),
        # Published category banner/icon presentation; anonymous read, no PII.
        ("GET", "/categories/presentation"),
        ("GET", "/categories/events/presentation"),
        ("GET", "/categories/services/presentation"),
        ("GET", "/categories/services"),
        # M17-P03 Vergeo Clips read surface. Public by design — the feed is a
        # discovery surface and its detail page is shareable/OG-rendered — and
        # published-only in every branch, so an anonymous reader sees exactly what
        # a logged-in one does. The ranking path returns the score breakdown for
        # an already-public clip: the formula is deliberately not a secret.
        # Every clip WRITE (upload, like, comment, report, view) is guarded.
        ("GET", "/clips/feed"),
        ("GET", "/clips/{clip_id}"),
        ("GET", "/clips/{clip_id}/comments"),
        ("GET", "/clips/{clip_id}/ranking"),
        ("GET", "/directory"),
        ("GET", "/directory/{slug}"),
        # "From other shops" rail under product/service/event pages: public
        # retail items from other ACTIVE shops only (no wholesale, no demo).
        ("GET", "/directory/{slug}/elsewhere"),
        # Public discovery BFF + anonymized aggregates (IP rate-limited).
        ("GET", "/discovery/home"),
        ("GET", "/discovery/popular-searches"),
        ("GET", "/discovery/trending"),
        ("GET", "/events"),
        ("GET", "/events/{slug}"),
        ("POST", "/events/{slug}/access/unlock"),
        ("GET", "/events/{slug}/calendar.ics"),
        ("GET", "/fingerprint"),
        ("GET", "/health"),
        ("GET", "/healthz"),
        ("GET", "/readyz"),
        ("GET", "/merch/slots"),
        # Admin-governed home feed (cache-friendly; optional bearer only personalises
        # the for_you section inside the handler) + fire-and-forget ad beacon that
        # only increments aggregates for live placements. Both IP rate-limited.
        ("GET", "/home/feed"),
        # Popular-now listing stream: public, keyset cursor, IP rate-limited.
        ("GET", "/home/stream"),
        # Public recommendation rails / live flash deals / published product Q&A —
        # read-only, IP rate-limited, same visibility rules as the PLP/PDP.
        ("GET", "/products/{slug}/recommendations"),
        ("GET", "/services/{service_id}/recommendations"),
        ("GET", "/events/{slug}/recommendations"),
        ("GET", "/deals"),
        ("GET", "/products/{slug}/questions"),
        ("POST", "/home/ads/events"),
        ("GET", "/public/config/commission-rates"),
        ("GET", "/public/config/storefront"),
        ("GET", "/public/config/busy-mode"),
        ("GET", "/public/config/areas"),
        # Pilot-hide booleans for customer/vendor nav gating (fail-open read).
        ("GET", "/public/config/pilot-hide"),
        ("GET", "/products/{slug}"),
        ("GET", "/products/{slug}/comparison"),
        ("GET", "/products/{slug}/related"),
        ("GET", "/products/{slug}/related-rails"),
        # D-required explicit pickup-branch selection for branch-tracked listings
        # (cart location remediation). Same eligibility gate as the PDP itself
        # (fetch_listing's 404-for-both-missing-and-ineligible rule); no auth
        # required to view which branches a listing is available at.
        ("GET", "/products/listings/{listing_id}/pickup-locations"),
        ("GET", "/reviews"),
        ("GET", "/search"),
        ("GET", "/search/nearby"),
        ("GET", "/search/suggest"),
        ("GET", "/service-reviews"),
        ("GET", "/services"),
        ("GET", "/services/{slug}"),
        # Wholesale supplies browse/detail (flag `wholesale_buyer`, fail-closed 404 when OFF).
        # Public prices by design; `can_buy` on the detail derives from the optional bearer
        # via get_business_access, and buying still needs a verified business buyer in cart.
        ("GET", "/supplies"),
        ("GET", "/supplies/{listing_id}"),
        # R02-P12b public derived licence badge: unauthenticated by design (storefront
        # trust signal). Discloses a boolean only — the vendor_licence_is_valid RPC
        # returns identical false for unknown vendors, so there is no existence oracle,
        # and licence numbers/dates/notes never leave the owner/admin surfaces.
        ("GET", "/vendors/{vendor_id}/licence-badge"),
    }
)

SIGNED_LINK_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/invoices/download"),
        # Unsubscribe link in alert emails: works without sign-in, the HMAC token names one
        # alert, GET only redirects to the page and POST only turns that alert off.
        ("GET", "/alerts/unsubscribe"),
        ("POST", "/alerts/unsubscribe"),
        # Same for marketing email: the token names one customer and POST only withdraws
        # that customer's "Send me offers" email consent.
        ("GET", "/marketing-email/unsubscribe"),
        ("POST", "/marketing-email/unsubscribe"),
    }
)


# ---------------------------------------------------------------------------
# Route enumeration + guard detection
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RouteEntry:
    method: str
    path: str
    auth_class: AuthClass
    required_roles: frozenset[str]

    @property
    def key(self) -> tuple[str, str]:
        return (self.method, self.path)

    @property
    def has_id_param(self) -> bool:
        return "{" in self.path


_DOC_PATHS = frozenset({"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"})


def _walk_route_node(node: object) -> Generator[APIRoute, None, None]:
    """Yield every endpoint under ``node`` with its full path and merged dependencies.

    Routers included inside other routers (for example the nested ``/admin/*`` routers)
    are wrapped in ``_IncludedRouter`` nodes, which hold the prefix and the extra
    dependencies of each ``include_router()`` call. ``effective_candidates()`` applies
    those, so the yielded objects carry the path and guards a request really meets.
    """
    if isinstance(node, APIRoute):
        yield node
        return
    candidates = getattr(node, "effective_candidates", None)
    if callable(candidates):  # an _IncludedRouter: recurse into its effective routes
        for child in candidates():
            yield from _walk_route_node(child)
        return
    if hasattr(node, "dependant") and hasattr(node, "methods") and hasattr(node, "path"):
        yield node  # type: ignore[misc]  # an effective route context (duck-typed APIRoute)
        return
    if getattr(node, "path", None) in _DOC_PATHS:
        return  # the interactive docs and the schema itself
    raise AssertionError(
        f"authz matrix: unknown route node {type(node).__name__}; FastAPI's routing "
        "internals changed, so routes could be skipped silently"
    )


def _iter_api_routes(app: FastAPI) -> Generator[APIRoute, None, None]:
    for route in app.routes:
        yield from _walk_route_node(route)


def _detect_dependency_guard(route: APIRoute) -> tuple[bool, frozenset[str]]:
    """Return (requires_authenticated_user, required_roles) from the dependant tree."""
    roles: set[str] = set()
    has_current_user = False
    stack = [route.dependant]
    seen: set[int] = set()
    while stack:
        dep = stack.pop()
        if id(dep) in seen:
            continue
        seen.add(id(dep))
        call = dep.call
        if call is get_current_user:
            has_current_user = True
        if call is require_admin_scope:
            roles |= {"admin", "moderator", "superadmin"}
        # require_role(...) returns a closure named `_require_role` closing over the
        # required-role frozenset.
        if call is not None and getattr(call, "__name__", "") == "_require_role":
            for cell in getattr(call, "__closure__", None) or ():
                value = cell.cell_contents
                if isinstance(value, frozenset):
                    roles |= {r for r in value if isinstance(r, str)}
        stack.extend(dep.dependencies)
    return has_current_user, frozenset(roles)


def _classify(route: APIRoute, method: str) -> RouteEntry:
    path = route.path
    if path.startswith("/internal/"):
        return RouteEntry(method, path, AuthClass.INTERNAL_TOKEN, frozenset())
    if path.startswith("/webhooks/"):
        return RouteEntry(method, path, AuthClass.WEBHOOK_SIGNED, frozenset())

    has_user, roles = _detect_dependency_guard(route)
    if roles:
        return RouteEntry(method, path, AuthClass.ROLE, roles)
    if has_user:
        return RouteEntry(method, path, AuthClass.AUTH_ANY, frozenset())

    key = (method, path)
    if key in SIGNED_LINK_ROUTES:
        return RouteEntry(method, path, AuthClass.SIGNED_LINK, frozenset())
    if key in PUBLIC_OPEN_ROUTES:
        return RouteEntry(method, path, AuthClass.PUBLIC_OPEN, frozenset())
    # Unclassified dependency-public route -> coverage trip-wire (see test below).
    return RouteEntry(method, path, AuthClass.PUBLIC_OPEN, frozenset({"__UNREGISTERED__"}))


def _build_matrix() -> list[RouteEntry]:
    app = create_app()
    entries: list[RouteEntry] = []
    seen: set[tuple[str, str]] = set()
    for route in _iter_api_routes(app):
        for method in sorted((route.methods or set()) - {"HEAD", "OPTIONS"}):
            entry = _classify(route, method)
            if entry.key in seen:
                continue
            seen.add(entry.key)
            entries.append(entry)
    entries.sort(key=lambda e: (e.path, e.method))
    return entries


ROUTES: list[RouteEntry] = _build_matrix()

# Protected routes = anything that requires *some* credential (auth/role/token/sig).
PROTECTED_CLASSES = {
    AuthClass.AUTH_ANY,
    AuthClass.ROLE,
    AuthClass.INTERNAL_TOKEN,
    AuthClass.WEBHOOK_SIGNED,
}


def expected_outcome(entry: RouteEntry, persona: Persona) -> Outcome:
    """Guard-layer expectation for (route, persona): 'allow' passes the authz guard."""
    cls = entry.auth_class
    if cls in (AuthClass.PUBLIC_OPEN, AuthClass.SIGNED_LINK):
        return "allow"
    if cls in (AuthClass.INTERNAL_TOKEN, AuthClass.WEBHOOK_SIGNED):
        # Machine-to-machine: no user persona carries the shared token/signature.
        return "deny"
    if cls is AuthClass.AUTH_ANY:
        return "deny" if persona is Persona.ANON else "allow"
    # ROLE
    if persona is Persona.ANON:
        return "deny"
    if persona is Persona.SUPERADMIN and entry.required_roles.intersection({"admin", "moderator"}):
        return "allow"
    return "allow" if PERSONA_ROLES[persona] & entry.required_roles else "deny"


# ---------------------------------------------------------------------------
# Live client helpers
# ---------------------------------------------------------------------------


# One app for the whole module: building it takes a fraction of a second and the matrix has
# thousands of cells. Tests that override a dependency clear the overrides when they finish.
@pytest.fixture(scope="module")
def app_instance() -> FastAPI:
    return create_app()


@pytest.fixture(scope="module")
def client(app_instance: FastAPI) -> Generator[TestClient, None, None]:
    # No `with`: startup hooks are not needed to reach the auth guard, and running them
    # for every parametrised case made the matrix take far too long.
    yield TestClient(app_instance, raise_server_exceptions=False)


def _concrete(path: str) -> str:
    # Any syntactically valid uuid/slug: denial short-circuits before the handler,
    # so the exact value is irrelevant.
    return re.sub(r"\{[^}]+\}", "00000000-0000-0000-0000-0000000000id", path)


def _override_user(app: FastAPI, persona: Persona) -> None:
    roles = PERSONA_ROLES[persona]
    owner = PERSONA_OWNER_ID[persona]

    def _fake_current_user() -> CurrentUser:
        return CurrentUser(id=owner, roles=roles, token="test-token")

    app.dependency_overrides[get_current_user] = _fake_current_user


def _request(client: TestClient, entry: RouteEntry) -> int:
    body: dict[str, object] | None = {} if entry.method in {"POST", "PATCH", "PUT"} else None
    response = client.request(entry.method, _concrete(entry.path), json=body)
    return int(response.status_code)


# ---------------------------------------------------------------------------
# Coverage / completeness
# ---------------------------------------------------------------------------


def test_matrix_matches_the_served_api() -> None:
    """Every operation the API publishes is in the matrix, and nothing else is.

    Compares with ``app.openapi()``, which FastAPI builds on its own, so a walk that
    silently skips a router shows up here whatever the router is.
    """
    served = {
        (method.upper(), path)
        for path, item in create_app().openapi()["paths"].items()
        for method in item
        if method.upper() not in {"HEAD", "OPTIONS"}
    }
    in_matrix = {e.key for e in ROUTES}
    assert served - in_matrix == set(), (
        f"served but not in the matrix: {sorted(served - in_matrix)}"
    )
    assert in_matrix - served == set(), (
        f"in the matrix but not served: {sorted(in_matrix - served)}"
    )


def test_every_route_is_classified() -> None:
    """Trip-wire: no business route may be dependency-public without being registered."""
    unregistered = [e for e in ROUTES if "__UNREGISTERED__" in e.required_roles]
    assert not unregistered, (
        "Unclassified dependency-public route(s) — a new endpoint may lack an authz "
        "guard, or must be added to PUBLIC_OPEN_ROUTES/SIGNED_LINK_ROUTES: "
        f"{[e.key for e in unregistered]}"
    )
    assert ROUTES, "no routes enumerated"


def test_matrix_covers_every_route_times_role() -> None:
    """100% route x role coverage — every cell has a defined expected outcome."""
    cells = 0
    for entry in ROUTES:
        for persona in ALL_PERSONAS:
            outcome = expected_outcome(entry, persona)
            assert outcome in ("allow", "deny")
            cells += 1
    assert cells == len(ROUTES) * len(ALL_PERSONAS)


def test_matrix_summary(capsys: pytest.CaptureFixture[str]) -> None:
    from collections import Counter

    by_class = Counter(e.auth_class.value for e in ROUTES)
    id_routes = [e for e in ROUTES if e.has_id_param and e.auth_class in PROTECTED_CLASSES]
    allow = sum(1 for e in ROUTES for p in ALL_PERSONAS if expected_outcome(e, p) == "allow")
    deny = len(ROUTES) * len(ALL_PERSONAS) - allow
    with capsys.disabled():
        print("\n[authz-matrix] route x method =", len(ROUTES))
        print("[authz-matrix] cells (routes x 6 personas) =", len(ROUTES) * len(ALL_PERSONAS))
        print("[authz-matrix]   allow =", allow, " deny =", deny)
        print("[authz-matrix] by auth class =", dict(sorted(by_class.items())))
        print("[authz-matrix] protected id-param routes (IDOR surface) =", len(id_routes))


# ---------------------------------------------------------------------------
# DENY assertions — live, guard short-circuits before any DB call
# ---------------------------------------------------------------------------

_ANON_PROTECTED = [e for e in ROUTES if e.auth_class in (AuthClass.AUTH_ANY, AuthClass.ROLE)]


@pytest.mark.parametrize("entry", _ANON_PROTECTED, ids=lambda e: f"{e.method} {e.path}")
def test_anonymous_denied_on_protected_routes(client: TestClient, entry: RouteEntry) -> None:
    """Anon must be rejected (401) by every authenticated/role route before the handler."""
    assert expected_outcome(entry, Persona.ANON) == "deny"
    status = _request(client, entry)
    assert status == 401, f"{entry.method} {entry.path}: anon expected 401, got {status}"


_ROLE_ROUTES = [e for e in ROUTES if e.auth_class is AuthClass.ROLE]
_WRONG_ROLE_CASES = [
    (e, p)
    for e in _ROLE_ROUTES
    for p in ALL_PERSONAS
    if p is not Persona.ANON and expected_outcome(e, p) == "deny"
]


@pytest.mark.parametrize(
    ("entry", "persona"),
    _WRONG_ROLE_CASES,
    ids=lambda x: f"{x.method} {x.path}" if isinstance(x, RouteEntry) else x.value,
)
def test_wrong_role_denied(app_instance: FastAPI, entry: RouteEntry, persona: Persona) -> None:
    """An authenticated user lacking the required role gets 403 (never reaches handler)."""
    _override_user(app_instance, persona)
    try:
        # No `with`: the app's startup hooks are not needed to reach the guard, and running
        # them for every one of the ~1,900 cells made this test far too slow.
        status = _request(TestClient(app_instance, raise_server_exceptions=False), entry)
    finally:
        app_instance.dependency_overrides.clear()
    assert status == 403, (
        f"{entry.method} {entry.path}: persona {persona.value} expected 403, got {status} "
        f"(route requires {sorted(entry.required_roles)})"
    )


_INTERNAL_ROUTES = [e for e in ROUTES if e.auth_class is AuthClass.INTERNAL_TOKEN]


@pytest.mark.parametrize("entry", _INTERNAL_ROUTES, ids=lambda e: f"{e.method} {e.path}")
def test_internal_endpoints_require_token(client: TestClient, entry: RouteEntry) -> None:
    """Every /internal/* endpoint rejects a request with no shared token (401)."""
    status = _request(client, entry)
    assert status == 401, f"{entry.method} {entry.path}: no-token expected 401, got {status}"


_WEBHOOK_ROUTES = [e for e in ROUTES if e.auth_class is AuthClass.WEBHOOK_SIGNED]


@pytest.mark.parametrize("entry", _WEBHOOK_ROUTES, ids=lambda e: f"{e.method} {e.path}")
def test_webhook_endpoints_reject_unsigned(
    client: TestClient, app_instance: FastAPI, entry: RouteEntry
) -> None:
    """Webhook endpoints never process an unsigned/unverified request (status >= 400)."""
    # WAHA deliberately audits rejection; isolate that write without replacing
    # signature verification or weakening the no-network boundary for other routes.
    audit_table = MagicMock(spec=["insert"])
    audit_query = MagicMock(spec=["execute"])
    audit_query.execute.return_value = SimpleNamespace(data=[])
    audit_table.insert.return_value = audit_query
    audit_client = SimpleNamespace(client=MagicMock(spec=["table"]))
    audit_client.client.table.return_value = audit_table
    is_waha_intake = entry.key == ("POST", "/webhooks/waha-intake")
    if is_waha_intake:
        app_instance.dependency_overrides[get_supabase_client] = lambda: audit_client
    try:
        status = _request(client, entry)
    finally:
        if is_waha_intake:
            app_instance.dependency_overrides.pop(get_supabase_client, None)
    assert status >= 400, (
        f"{entry.method} {entry.path}: unsigned webhook must not be accepted, got {status}"
    )
    if is_waha_intake:
        assert status == 403
        audit_client.client.table.assert_called_once_with("intake_events")
        audit_table.insert.assert_called_once_with(
            {
                "kind": "ingestion",
                "disposition": "rejected_auth",
                "vendor_id": None,
                "session_id": None,
                "provider_event_id": None,
                "message_kind": None,
                "detail": {},
            }
        )
        audit_query.execute.assert_called_once_with()


# ---------------------------------------------------------------------------
# IDOR — API-boundary necessary condition (no unauthenticated object reference)
# ---------------------------------------------------------------------------

_ID_PROTECTED = [e for e in ROUTES if e.has_id_param and e.auth_class in PROTECTED_CLASSES]


@pytest.mark.parametrize("entry", _ID_PROTECTED, ids=lambda e: f"{e.method} {e.path}")
def test_idor_id_routes_deny_anonymous(client: TestClient, entry: RouteEntry) -> None:
    """No id-bearing protected route may be reached anonymously (never 200 with an id).

    Authenticated cross-owner isolation (other-owner id -> 403/404) is proven at the DB
    layer by tests/rls and live by scripts/security/pentest-lite.sh.
    """
    status = _request(client, entry)
    assert status != 200, f"{entry.method} {entry.path}: anon reached an object reference"
    assert status in (401, 403), (
        f"{entry.method} {entry.path}: expected auth denial (401/403), got {status}"
    )


# ---------------------------------------------------------------------------
# Admin surface — an independent rule, not derived from how each route is built
# ---------------------------------------------------------------------------
# The cells above are built from the guard each route happens to carry, so a guard that is
# deleted from a router would just reclassify its routes. This rule states what must be
# true of every /admin route, whatever its code says.

ADMIN_ROLES = frozenset({"admin", "moderator", "superadmin"})

# Admin routes that are not gated by a role dependency because they check permissions
# themselves. Each one is tested live below; do not add to this set without a live test.
ADMIN_SELF_CHECKING_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        # require_route_permission: the route map decides, `admin` gets no blanket pass.
        ("GET", "/admin/audit-log"),
        # Checks the caller's permission set in the handler and answers 403 to anyone
        # without an admin role.
        ("GET", "/admin/me/permissions"),
    }
)

_ADMIN_ROUTES = [e for e in ROUTES if e.path.startswith("/admin/") or e.path == "/admin"]


def test_admin_surface_is_enumerated_in_full() -> None:
    """The nested /admin/* routers must be in the matrix (they were once skipped)."""
    keys = {e.key for e in ROUTES}
    for key in (
        ("DELETE", "/admin/home-feed/sections/{section_id}"),
        ("GET", "/admin/ads/placements"),
        ("PATCH", "/admin/vendor-plans/{plan_key}"),
    ):
        assert key in keys, f"{key} is not in the authz matrix: nested routers are being skipped"
    assert len(_ADMIN_ROUTES) > 250


@pytest.mark.parametrize("entry", _ADMIN_ROUTES, ids=lambda e: f"{e.method} {e.path}")
def test_every_admin_route_requires_an_admin_role(entry: RouteEntry) -> None:
    """No /admin route may be public, open to any signed-in user, or open to a non-admin role."""
    if entry.key in ADMIN_SELF_CHECKING_ROUTES:
        assert entry.auth_class is AuthClass.AUTH_ANY, (
            f"{entry.key} is listed as self-checking but now carries {entry.auth_class.value}; "
            "update ADMIN_SELF_CHECKING_ROUTES and its live test"
        )
        return
    assert entry.auth_class is AuthClass.ROLE, (
        f"{entry.method} {entry.path} is {entry.auth_class.value}: an /admin route must be "
        "gated by an admin role"
    )
    assert entry.required_roles <= ADMIN_ROLES, (
        f"{entry.method} {entry.path} is open to non-admin role(s): "
        f"{sorted(entry.required_roles - ADMIN_ROLES)}"
    )


def test_self_checking_admin_routes_are_still_listed_routes() -> None:
    """A removed route must leave the list, so the list cannot hide a new open route."""
    keys = {e.key for e in ROUTES}
    assert ADMIN_SELF_CHECKING_ROUTES <= keys


@pytest.mark.parametrize("persona", [Persona.CUSTOMER, Persona.VENDOR, Persona.OTHER_CUSTOMER])
@pytest.mark.parametrize("path", ["/admin/audit-log", "/admin/me/permissions"], ids=lambda p: p)
def test_self_checking_admin_routes_deny_non_admin_users(
    app_instance: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
    persona: Persona,
    path: str,
) -> None:
    """A signed-in customer or vendor is refused (403), even when their permission set is empty."""
    # No database: the permission lookup is replaced by "this user holds no admin permission".
    monkeypatch.setattr("app.core.auth.load_admin_permissions", lambda *_a, **_k: set())
    monkeypatch.setattr("app.routers.admin_roles.load_admin_permissions", lambda *_a, **_k: set())
    monkeypatch.setattr("app.core.auth.record_denied_admin_attempt", lambda *_a, **_k: None)
    _override_user(app_instance, persona)
    try:
        response = TestClient(app_instance, raise_server_exceptions=False).get(path)
    finally:
        app_instance.dependency_overrides.clear()
    assert response.status_code == 403, f"{path}: {persona.value} got {response.status_code}"


@pytest.mark.parametrize("path", ["/admin/audit-log", "/admin/me/permissions"], ids=lambda p: p)
def test_self_checking_admin_routes_deny_anonymous(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 401


# ---------------------------------------------------------------------------
# ALLOW cells — structural (no handler executes)
# ---------------------------------------------------------------------------


def test_public_routes_have_no_auth_guard() -> None:
    """Registered public routes must genuinely carry no bearer/role dependency."""
    app = create_app()
    guard_by_key: dict[tuple[str, str], tuple[bool, frozenset[str]]] = {}
    for route in _iter_api_routes(app):
        has_user, roles = _detect_dependency_guard(route)
        for method in sorted((route.methods or set()) - {"HEAD", "OPTIONS"}):
            guard_by_key[(method, route.path)] = (has_user, roles)

    for key in PUBLIC_OPEN_ROUTES | SIGNED_LINK_ROUTES:
        has_user, roles = guard_by_key.get(key, (False, frozenset()))
        assert not has_user and not roles, (
            f"{key} is registered public but carries an auth dependency "
            f"(user={has_user}, roles={sorted(roles)})"
        )


def test_role_routes_expose_expected_role_guard() -> None:
    """Sanity: role-gated routes require only known personas' roles (allow cells valid)."""
    known = {"customer", "vendor", "admin", "moderator", "superadmin"}
    for entry in _ROLE_ROUTES:
        assert entry.required_roles, f"{entry.key} classified ROLE but no roles detected"
        unknown = entry.required_roles - known
        assert not unknown, f"{entry.key} requires unmodeled role(s) {sorted(unknown)}"
        # At least one persona must be able to satisfy each role route (no dead route).
        assert any(expected_outcome(entry, p) == "allow" for p in ALL_PERSONAS), (
            f"{entry.key} is unreachable by any modeled persona"
        )
