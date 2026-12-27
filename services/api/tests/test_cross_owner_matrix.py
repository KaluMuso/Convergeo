"""C-T1 (B2 gap A1): cross-owner (IDOR) matrix over every id-in-path route.

The API reads and writes through the service-role client, so Postgres RLS does not
protect it: each handler's own ownership check is the only barrier. This test
enumerates every authenticated, non-admin route that takes a path parameter and calls
it as a SECOND user against data that belongs to persona A, then asserts:

* the response is not 2xx/3xx (403/404/409/422 etc. all count as refused), and
* the handler made no write (insert/update/upsert/delete/rpc) on the data.

How "owned by A" is faked: ``PoisonClient`` has no real tables. Any select returns a
row whose every column is persona A's id, UNLESS an ``eq`` filter pins the query to
the caller (an owner-scoped query), which returns nothing, exactly as Postgres would.
So a handler that checks ``row.customer_id == me`` or scopes its query by the caller
refuses; a handler that forgets either one answers 2xx or writes, and is caught.

Contributors: the four dicts/sets near the top are the whole policy. ``SHARED_ID_ROUTES``
(legitimately open to any signed-in user), ``IDEMPOTENT_SCOPED_DELETES`` (204 either way,
nothing of A's touched), ``KNOWN_BROKEN`` (strict xfail + issue) and ``UNVERIFIED`` (routes this
fake cannot prove; a trip-wire keeps it exact). Every feature flag reads ON here, and a refusal
only counts if it is an ownership refusal, not ``feature_disabled``.

Intentionally shared routes live in ``SHARED_ID_ROUTES`` with a reason. A route that
is really broken is marked ``xfail(strict=True)`` via ``KNOWN_BROKEN`` and needs a
filed issue; never a skip. ``test_checker_*`` proves the checker itself fails on a
vulnerable route, so a green matrix is not vacuous.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated, Any

import pytest
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.main import create_app
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from tests.helpers.authz_fakes import PoisonClient
from tests.test_authz_matrix import ROUTES, AuthClass, RouteEntry

OWNER_A = "00000000-0000-0000-0000-0000000c0001"  # whose data every poisoned row carries
CALLER_CUSTOMER = "00000000-0000-0000-0000-0000000c0002"
CALLER_VENDOR = "00000000-0000-0000-0000-0000000e0002"
CALLER_VENDOR_ROW = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"  # caller's own vendor profile
OBJECT_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"

ADMIN_ROLES = frozenset({"admin", "moderator", "superadmin"})

# RPCs that only touch the CALLER's own bookkeeping (rate-limit counters), not the object.
CALLER_SCOPED_RPCS = frozenset({"bump_rate_counter", "my_contact_requests"})

# (METHOD, path) -> why any authenticated caller may legitimately succeed.
SHARED_ID_ROUTES: dict[tuple[str, str], str] = {
    ("POST", "/jobs/{job_id}/quotes"): (
        "An active vendor matched to the job (quotes.py _assert_provider_matched) may quote it;"
        " the quote row carries the caller's own vendor id."
    ),
    ("GET", "/jobs/{job_id}/quotes"): (
        "A matched provider may list, but gets only their own quotes. The poisoned fake makes"
        " any vendor look matched; test_quotes.py TestAuthz proves the refusals."
    ),
    ("POST", "/qa/{kind}/{item_id}/flag"): (
        "Community flagging: any signed-in user may flag any Q&A item (bumps flag_count). "
        "One flag per user per item (qa_flags, #1526); test_retention_and_recommendations "
        "proves repeat flags are a no-op."
    ),
    (
        "DELETE",
        "/contacts/{user_id}",
    ): "{user_id} is the TARGET contact; acts as the caller (p_actor).",
    (
        "POST",
        "/contacts/{user_id}/block",
    ): "{user_id} is the user being blocked; acts as the caller.",
    (
        "POST",
        "/contacts/{user_id}/report",
    ): "{user_id} is the user reported; row carries the reporter.",
    (
        "GET",
        "/people/{handle}",
    ): "Public-ish profile card lookup by handle, resolved as the caller.",
    ("PUT", "/vendors/{vendor_id}/follow"): (
        "Any signed-in user may follow any active vendor; the id is the TARGET, and the "
        "only row written carries the caller's own user_id."
    ),
    ("DELETE", "/vendors/{vendor_id}/follow"): (
        "Unfollow: deletes only the caller's own (user_id, vendor_id) row; idempotent 204."
    ),
}

# Routes this matrix cannot prove (see test_unverified_routes_are_exactly_the_listed_ones).
# Follow-up: DB-backed coverage in tests/lane_d for the 500s, richer bodies for the 422s.
_NO_DB = "crashed on the fake (raw-SQL path): a real database is needed to prove ownership"
_BODY = "body/query not synthesizable from the schema, so the handler was not reached"
_STATE = "stopped by a state check; ownership layer not isolated"
_GATE = "refused by a flag/KYC gate that fires before ownership (not an ownership refusal)"
UNVERIFIED: dict[tuple[str, str], str] = {
    ("GET", "/organiser/events/{event_id}"): _GATE,
    ("PATCH", "/organiser/events/{event_id}"): _GATE,
    ("POST", "/organiser/events/{event_id}/cancel"): _GATE,
    ("POST", "/organiser/events/{event_id}/end"): _GATE,
    ("POST", "/organiser/events/{event_id}/publish"): _GATE,
    ("GET", "/vendor/ai-assist/catalog/{product_id}/options"): _GATE,
    ("POST", "/vendor/ai-media/illustration/{suggestion_id}/accept"): _GATE
    + "; covered by test_ai_media_illustration.py",
    ("POST", "/clips/{clip_id}/comments"): _GATE,
    ("GET", "/vendor/event-collaboration/requests/{request_id}"): _GATE,
    ("PATCH", "/vendor/event-collaboration/requests/{request_id}"): _GATE,
    ("POST", "/vendor/event-collaboration/requests/{request_id}/approve"): _GATE,
    ("POST", "/vendor/event-collaboration/requests/{request_id}/decline"): _GATE,
    ("POST", "/vendor/event-collaboration/requests/{request_id}/publish"): _GATE,
    ("POST", "/vendor/event-collaboration/requests/{request_id}/request-changes"): _GATE,
    ("POST", "/vendor/event-collaboration/requests/{request_id}/submit"): _GATE,
    ("DELETE", "/account/addresses/{address_id}"): _NO_DB
    + "; covered by test_account_addresses_authz.py",
    ("GET", "/account/addresses/{address_id}"): _NO_DB
    + "; covered by test_account_addresses_authz.py",
    ("PATCH", "/account/addresses/{address_id}"): _BODY
    + "; covered by test_account_addresses_authz.py",
    ("GET", "/account/orders/{order_id}/delivery"): _NO_DB,
    ("GET", "/account/orders/{order_id}/delivery-pin"): _NO_DB
    + "; covered by test_delivery_pin_db.py (only the buyer reads the PIN)",
    ("GET", "/account/orders/{order_id}/door-payment"): _NO_DB
    + "; covered by test_owner_scoped_artifacts.py",
    ("POST", "/account/orders/{order_id}/door-payment"): _NO_DB
    + "; covered by test_owner_scoped_artifacts.py",
    ("POST", "/account/orders/{order_id}/door-payment/poll"): _NO_DB
    + "; covered by test_owner_scoped_artifacts.py",
    ("POST", "/account/tickets/{ticket_id}/cancel"): _NO_DB
    + "; covered by test_wallet_tickets_authz.py",
    ("GET", "/account/tickets/{ticket_id}/cancel-policy"): _NO_DB
    + "; covered by test_wallet_tickets_authz.py",
    ("POST", "/account/tickets/{ticket_id}/reschedule-opt-out"): _NO_DB
    + "; covered by test_wallet_tickets_authz.py",
    ("DELETE", "/cart/tickets/{line_id}"): _NO_DB,
    ("GET", "/disputes/orders/{order_id}"): _NO_DB + "; covered by test_disputes_authz.py",
    ("POST", "/me/free-bookings/{booking_id}/cancel"): _NO_DB
    + "; covered by tests/rls/test_free_booking_transition_authz_db.py",
    ("POST", "/products/{slug}/questions"): _NO_DB,
    ("POST", "/questions/{question_id}/answers"): _NO_DB,
    ("POST", "/questions/{question_id}/review"): _NO_DB,
    ("POST", "/returns/{return_id}/respond"): _NO_DB,
    ("POST", "/services/{service_id}/book"): _STATE,
    ("POST", "/services/{service_id}/request-free"): _NO_DB,
    ("POST", "/vendor/businesses/{business_id}/branches"): _BODY,
    ("POST", "/vendor/free-bookings/{booking_id}/accept"): _NO_DB,
    ("POST", "/vendor/free-bookings/{booking_id}/decline"): _NO_DB,
    ("GET", "/vendor/listings/canonical/{product_id}"): _BODY,
    ("PATCH", "/vendor/offers/{offer_id}"): _BODY,
    ("POST", "/disputes/{dispute_id}/respond"): _NO_DB + "; covered by test_disputes_authz.py",
    ("GET", "/vendor/orders/{order_id}/delivery"): _NO_DB
    + "; covered by test_vendor_order_actions_authz.py",
    ("POST", "/vendor/orders/{order_id}/delivered"): _NO_DB
    + "; covered by test_delivery_pin_db.py (wrong shop never burns a PIN try)",
}

# Idempotent deletes pinned to the caller (``.eq(id, X).eq(user_id, me)``): they answer
# 204 whether or not a row matched, and change nothing of A's. The write check still
# applies (an UNSCOPED write would fail the test); only the 2xx rule is waived.
IDEMPOTENT_SCOPED_DELETES: frozenset[tuple[str, str]] = frozenset(
    {
        ("DELETE", "/me/saved-searches/{search_id}"),
        ("DELETE", "/me/listing-alerts/{alert_id}"),
    }
)

# Column values a poisoned row needs so the handler gets past a state check to its ownership
# check (e.g. the payment must be a card payment before the card routes look at its owner).
ROW_OVERRIDES: dict[tuple[str, str], dict[str, Any]] = {
    ("GET", "/payments/card/{payment_id}/session"): {"rail": "card"},
    ("POST", "/payments/card/{payment_id}/verify"): {"rail": "card"},
}

# Valid bodies the schema generator cannot guess (cross-field rules).
BODY_OVERRIDES: dict[tuple[str, str], dict[str, Any]] = {
    ("POST", "/organiser/events/{event_id}/team"): {"role": "manager", "phone": "0971234567"},
}

# (METHOD, path) -> issue / note. Strict xfail: fixing the route turns the xfail into a
# failure that tells you to delete the entry.
KNOWN_BROKEN: dict[tuple[str, str], str] = {}


@dataclass(frozen=True)
class Case:
    entry: RouteEntry
    persona_id: str
    roles: frozenset[str]

    @property
    def id(self) -> str:
        return f"{self.entry.method} {self.entry.path}"


def _eligible(entry: RouteEntry) -> Case | None:
    if entry.auth_class not in (AuthClass.AUTH_ANY, AuthClass.ROLE):
        return None
    if not entry.has_id_param:
        return None
    if entry.required_roles & ADMIN_ROLES:
        return None  # admin surfaces are role-gated, not owner-scoped
    if "vendor" in entry.required_roles:
        return Case(entry, CALLER_VENDOR, frozenset({"vendor"}))
    roles = frozenset({"customer"}) | (entry.required_roles - {"__UNREGISTERED__"})
    return Case(entry, CALLER_CUSTOMER, roles)


CASES: list[Case] = [c for c in map(_eligible, ROUTES) if c is not None]


def _concrete(path: str) -> str:
    path = path.replace("{kind}", "questions")  # a Literal["questions", "answers"] path param
    return re.sub(r"\{[^}]+\}", OBJECT_ID, path)


def _dummy(
    schema: dict[str, Any],
    spec: dict[str, Any],
    depth: int = 0,
    name: str = "",
    allow_first_prop: bool = False,
) -> Any:
    """Smallest value that satisfies a JSON schema (enough to get past validation)."""
    if "$ref" in schema:
        node: Any = spec
        for part in schema["$ref"].lstrip("#/").split("/"):
            node = node[part]
        return _dummy(node, spec, depth + 1, name, allow_first_prop)
    for key in ("anyOf", "oneOf"):
        if key in schema:
            options = [o for o in schema[key] if o.get("type") != "null"]
            return _dummy(options[0] if options else {}, spec, depth + 1, name, allow_first_prop)
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    if kind == "string":
        if schema.get("format") == "uuid":
            return OBJECT_ID
        if re.search(r"phone|msisdn", name):
            return "0971234567"  # a valid Zambian mobile number
        if name == "id" or name.endswith(("_id", "ids")):
            return OBJECT_ID
        return "x" * max(int(schema.get("minLength", 1)), 1)
    if kind == "integer":
        return max(int(schema.get("minimum", 1)), 1)
    if kind == "number":
        return max(float(schema.get("minimum", 1)), 1.0)
    if kind == "boolean":
        return False
    if kind == "array":
        if int(schema.get("minItems", 0)) >= 1 and depth < 5:
            return [_dummy(schema.get("items", {}), spec, depth + 1, name)]
        return []
    if kind == "object" or "properties" in schema:
        if depth > 4:
            return {}
        props = schema.get("properties", {})
        wanted = [k for k in schema.get("required", []) if k in props]
        if not wanted and props and depth == 1 and allow_first_prop:
            wanted = [next(iter(props))]  # PATCH "at least one field": send the first one
        return {k: _dummy(props[k], spec, depth + 1, k) for k in wanted}
    return "x"


def _body_for(spec: dict[str, Any], method: str, path: str) -> dict[str, Any] | None:
    op = spec["paths"].get(path, {}).get(method.lower(), {})
    media = op.get("requestBody", {}).get("content", {}).get("application/json")
    if (method, path) in BODY_OVERRIDES:
        return BODY_OVERRIDES[(method, path)]
    return _dummy(media["schema"], spec, 0, "", method == "PATCH") if media else None


def _query_for(spec: dict[str, Any], method: str, path: str) -> dict[str, Any]:
    op = spec["paths"].get(path, {}).get(method.lower(), {})
    return {
        p["name"]: _dummy(p.get("schema", {}), spec, 0, p["name"])
        for p in op.get("parameters", [])
        if p.get("in") == "query" and p.get("required")
    }


class _Harness:
    """One app for the whole module: per-case caller + fake DB are swapped in place."""

    def __init__(self) -> None:
        self.app: FastAPI = create_app()
        self.spec: dict[str, Any] = self.app.openapi()
        self.results: dict[str, int] = {}
        self.codes: dict[str, str] = {}
        self.db = PoisonClient(owner=OWNER_A, caller_ids=frozenset())
        self.user = CurrentUser(id=CALLER_CUSTOMER, roles=frozenset({"customer"}), token="t")
        self.app.dependency_overrides[get_current_user] = lambda: self.user
        wrapper = _Wrapper(self)
        self.app.dependency_overrides[get_supabase_client] = lambda: wrapper

    def call(self, case: Case) -> tuple[int, PoisonClient]:
        self.user = CurrentUser(id=case.persona_id, roles=case.roles, token="t")
        self.db = PoisonClient(
            owner=OWNER_A,
            caller_ids=frozenset({case.persona_id, CALLER_VENDOR_ROW}),
            overrides=ROW_OVERRIDES.get(case.entry.key),
            caller_rows={
                "vendors": {
                    "id": CALLER_VENDOR_ROW,
                    "owner_user_id": case.persona_id,
                    "status": "active",
                }
            },
        )
        entry = case.entry
        with TestClient(self.app, raise_server_exceptions=False) as client:
            resp = client.request(
                entry.method,
                _concrete(entry.path),
                params=_query_for(self.spec, entry.method, entry.path),
                json=_body_for(self.spec, entry.method, entry.path),
            )
        self.results[case.id] = resp.status_code
        try:
            self.codes[case.id] = str(resp.json().get("error", {}).get("code", ""))
        except ValueError:
            self.codes[case.id] = ""
        return resp.status_code, self.db


class _Wrapper:
    def __init__(self, harness: _Harness) -> None:
        self._h = harness

    @property
    def client(self) -> PoisonClient:
        return self._h.db


@pytest.fixture(scope="module")
def _module_harness() -> Iterator[_Harness]:
    mp = pytest.MonkeyPatch()
    # Raw-SQL routes must fail fast AND identically on every machine, so point them at a
    # closed port instead of whatever database the developer may have running.
    mp.setenv("SUPABASE_DB_URL", "postgresql://nobody:nobody@127.0.0.1:1/none")
    mp.setenv("SUPABASE_DB_POOL_TIMEOUT", "0.2")
    yield _Harness()  # create_app() is slow: build it once per module
    mp.undo()


@pytest.fixture
def harness(_module_harness: _Harness, monkeypatch: pytest.MonkeyPatch) -> _Harness:
    wrapper = _Wrapper(_module_harness)
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: wrapper)
    monkeypatch.setattr("app.supabase_client.get_supabase_service_client", lambda: wrapper)
    # The fake client has no Auth admin API. Answer the confirmed-phone lookup with a
    # confirmed number that is not persona A's, so ticket transfer routes still reach the
    # ownership refusal (403) instead of an Auth outage (503).
    monkeypatch.setattr(
        "app.routers.ticket_transfer.lookup_confirmed_phone_strict",
        lambda _client, *, user_id: "+260000000000",
    )
    return _module_harness


def _proves_ownership(status: int, code: str) -> bool:
    """403/404 with an ownership-style error code. A 404 ``feature_disabled`` or a 403
    ``kyc_required`` is a gate that fires BEFORE any ownership logic, so it proves nothing."""
    return status in (403, 404) and (code == "forbidden" or code.endswith("not_found"))


def _verdict(status: int, db: PoisonClient, *, allow_2xx: bool = False) -> list[str]:
    problems = []
    if 200 <= status < 400 and not allow_2xx:
        problems.append(f"answered {status} to a non-owner")
    real = [w for w in db.writes if not (w[0] == "rpc" and w[1] in CALLER_SCOPED_RPCS)]
    if real:
        problems.append(f"wrote on a non-owner's behalf: {real[:3]}")
    return problems


def _param(case: Case) -> Any:
    marks = []
    if (case.entry.method, case.entry.path) in KNOWN_BROKEN:
        marks.append(pytest.mark.xfail(strict=True, reason=KNOWN_BROKEN[case.entry.key]))
    return pytest.param(case, id=case.id, marks=marks)


@pytest.mark.parametrize("case", [_param(c) for c in CASES if c.entry.key not in SHARED_ID_ROUTES])
def test_cross_owner_id_route_refuses_and_writes_nothing(harness: _Harness, case: Case) -> None:
    status, db = harness.call(case)
    problems = _verdict(status, db, allow_2xx=case.entry.key in IDEMPOTENT_SCOPED_DELETES)
    assert not problems, f"{case.id}: {'; '.join(problems)}"


def test_matrix_is_not_empty_and_shared_list_is_current() -> None:
    assert len(CASES) >= 100, f"only {len(CASES)} id-in-path routes found; enumeration broke"
    live = {c.entry.key for c in CASES}
    stale = [
        k for k in {*SHARED_ID_ROUTES, *KNOWN_BROKEN, *IDEMPOTENT_SCOPED_DELETES} if k not in live
    ]
    assert not stale, f"entries for routes that no longer exist or are not eligible: {stale}"


def test_every_shared_route_has_a_reason() -> None:
    assert all(reason.strip() for reason in SHARED_ID_ROUTES.values())


def test_unverified_routes_are_exactly_the_listed_ones(harness: _Harness) -> None:
    """Honesty trip-wire. A route "passes" the matrix when it is refused 403/404 (or is an
    allowed idempotent delete). Anything else (500 from a raw-SQL path with no DB here,
    422 from a body the schema generator cannot build, 409 from a state check) did NOT
    prove the ownership layer, so it must be listed in ``UNVERIFIED`` with its reason.
    The list may neither miss a route (a regression hides) nor keep a fixed one."""
    actual: dict[tuple[str, str], int] = {}
    for case in CASES:
        if case.entry.key in SHARED_ID_ROUTES:
            continue
        status = harness.results.get(case.id)
        if status is None:
            status, _db = harness.call(case)
        code = harness.codes[case.id]
        if _proves_ownership(status, code) or case.entry.key in IDEMPOTENT_SCOPED_DELETES:
            continue
        actual[case.entry.key] = status
    listed = set(UNVERIFIED)
    assert set(actual) == listed, (
        f"newly unverified (add with a reason): {sorted(set(actual) - listed)}; "
        f"now verified (remove from UNVERIFIED): {sorted(listed - set(actual))}"
    )


# --------------------------------------------------------------------------- checker self-test


def _current() -> CurrentUser:
    return CurrentUser(id=CALLER_CUSTOMER, roles=frozenset({"customer"}), token="t")


def _vulnerable_app() -> FastAPI:
    app = FastAPI()

    @app.get("/orders/{order_id}")
    def leaky_get(order_id: str, user: Annotated[CurrentUser, Depends(_current)]) -> dict[str, str]:
        return {"order_id": order_id}  # forgot the ownership check

    @app.post("/orders/{order_id}/cancel")
    def leaky_write(
        order_id: str, user: Annotated[CurrentUser, Depends(_current)]
    ) -> dict[str, bool]:
        from tests.helpers.authz_fakes import RecordingClient

        RecordingClient().table("orders").update({"status": "cancelled"}).execute()
        return {"ok": True}

    return app


def test_checker_flags_a_route_that_answers_a_non_owner() -> None:
    with TestClient(_vulnerable_app()) as client:
        status = client.get(f"/orders/{OBJECT_ID}").status_code
    assert _verdict(status, PoisonClient(owner=OWNER_A, caller_ids=frozenset())) != []


def test_checker_flags_a_write_made_for_a_non_owner() -> None:
    db = PoisonClient(owner=OWNER_A, caller_ids=frozenset())
    db.table("orders").update({"status": "cancelled"}).execute()
    assert any("wrote" in p for p in _verdict(404, db))


def test_checker_accepts_a_proper_refusal() -> None:
    assert _verdict(404, PoisonClient(owner=OWNER_A, caller_ids=frozenset())) == []
