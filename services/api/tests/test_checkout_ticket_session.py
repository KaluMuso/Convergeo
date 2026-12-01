"""Regression: POST /checkout/session with an event ticket must not 500.

``reserve_ticket_gmv`` resolves the organiser's KYC tier through
``resolve_vendor_eligibility`` which needs the ServiceRoleClient *wrapper*
(``.client.table``). The router used to hand it the raw ``service.client``, so
every ticket cart died with ``AttributeError`` at ``kyc/eligibility.py``, the
hold was claimed, then voided. The raw client below deliberately has no
``.client`` attribute (a MagicMock would hide the bug).
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import ExitStack
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.main import create_app
from app.services.cart.tickets import TicketCartLine
from app.services.kyc import eligibility
from fastapi.testclient import TestClient

CUSTOMER_ID = "11111111-1111-1111-1111-111111111111"
VENDOR_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
EVENT_ID = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
CART_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"


class _Query:
    def __init__(self, data: Any) -> None:
        self._data = data

    def __getattr__(self, _name: str) -> Any:
        return lambda *a, **k: self

    def execute(self) -> Any:
        return SimpleNamespace(data=self._data)


class _RawClient:
    """Supabase-client stand-in: only ``.table`` (no ``.client`` attribute)."""

    def __init__(self, tier: int | None = None, *, events_live: bool = True) -> None:
        self.inserts: list[tuple[str, Any]] = []
        self.tier = tier
        self.events_live = events_live

    def table(self, name: str) -> Any:
        client = self

        class _T(_Query):
            def insert(self, row: Any) -> _Query:
                client.inserts.append((name, row))
                return self

        if name == "feature_flags":
            return _T({"enabled": client.events_live})
        if name == "vendors":
            return _T({"id": VENDOR_ID, "status": "active", "kyc_tier": self.tier})
        if name == "kyc_records":
            if self.tier is None:
                return _T([])
            rec = {"id": "r1", "vendor_id": VENDOR_ID, "tier": self.tier, "status": "approved"}
            return _T([rec])
        return _T([])


class _Stop(Exception):
    """Raised right after the reservation, once the code under test has run."""


@pytest.fixture
def client() -> Generator[tuple[TestClient, SimpleNamespace], None, None]:
    service = SimpleNamespace(client=_RawClient())
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        id=CUSTOMER_ID, roles=frozenset({"customer"}), token="t"
    )

    def _svc() -> Generator[object, None, None]:
        yield service

    app.dependency_overrides[get_supabase_client] = _svc
    yield TestClient(app, raise_server_exceptions=True), service
    app.dependency_overrides.clear()


LINE = TicketCartLine(
    id="dddddddd-dddd-dddd-dddd-dddddddddddd",
    ticket_type_id="11111111-aaaa-aaaa-aaaa-111111111111",
    instance_id="22222222-aaaa-aaaa-aaaa-222222222222",
    event_id=EVENT_ID,
    vendor_id=VENDOR_ID,
    qty=1,
    unit_price_ngwee=10_000,
    event_title="Gig",
    type_name="GA",
    kind="paid",
    fee_payer="buyer",
)


def _post_session(
    http: TestClient, run_sql: Any, *, expect_stop: bool
) -> tuple[Any, MagicMock, MagicMock, MagicMock]:
    """POST a ticket-only cart; stub only DB/IO edges, keep hold + GMV + KYC real."""
    claim = MagicMock(return_value=SimpleNamespace(claimed=True, ticket_ids=["t1"]))
    release = MagicMock()
    expire = MagicMock()
    ck = "app.routers.checkout."
    with ExitStack() as stack:
        stack.enter_context(patch(ck + "get_user_client", return_value=MagicMock()))
        stack.enter_context(patch(ck + "_fetch_active_cart_by_user", return_value={"id": CART_ID}))
        stack.enter_context(patch(ck + "_fetch_cart_items", return_value=[]))
        stack.enter_context(patch(ck + "load_cart_ticket_lines", return_value=[LINE]))
        stack.enter_context(patch(ck + "require_purchasable"))
        stack.enter_context(patch(ck + "fetch_listings_for_items", return_value={}))
        stack.enter_context(patch(ck + "_rederive_line_prices", return_value=[]))
        stack.enter_context(patch(ck + "_build_line_views", return_value=[]))
        stack.enter_context(
            patch(ck + "price_unified", side_effect=lambda lv, tl, *a, **k: (lv, tl, None))
        )
        stack.enter_context(patch(ck + "_supersede_own_pending_sessions"))
        stack.enter_context(patch(ck + "get_reservation_ttl_minutes", return_value=15))
        stack.enter_context(patch(ck + "expire_checkout_group_if_unpaid", expire))
        stack.enter_context(patch(ck + "_release_session_holds", release))
        stack.enter_context(patch(ck + "_fetch_vendor_names", side_effect=_Stop))
        stack.enter_context(patch("app.services.tickets.inventory.claim_ticket", claim))
        stack.enter_context(patch("app.services.cart.tickets._insert_holds"))
        stack.enter_context(patch("app.services.cart.tickets.run_sql_script", side_effect=run_sql))
        stack.enter_context(
            patch("app.services.events.gmv_reservation.run_sql_script", side_effect=run_sql)
        )
        stack.enter_context(
            patch("app.services.events.gmv_cap.run_sql_script", side_effect=run_sql)
        )
        spy = stack.enter_context(
            patch.object(eligibility, "_load_vendor_row", wraps=eligibility._load_vendor_row)
        )
        if expect_stop:
            with pytest.raises(_Stop):
                http.post("/checkout/session")
            return None, claim, spy, release
        return http.post("/checkout/session"), claim, spy, release


def _sql_recorder(sql: list[str], *, reject: bool = False) -> Any:
    def _run(script: str, *a: Any, **k: Any) -> Any:
        sql.append(script)
        if reject and "app.gmv_reservation_accepted" in script:
            return SimpleNamespace(ok=False, error="organiser_gmv_cap_exceeded", rows=[])
        return SimpleNamespace(ok=True, error=None, rows=["0"])

    return _run


def test_ticket_session_reserves_gmv_with_service_wrapper(
    client: tuple[TestClient, SimpleNamespace],
) -> None:
    http, service = client
    sql: list[str] = []
    _, claim, spy, _ = _post_session(http, _sql_recorder(sql), expect_stop=True)

    # Past the GMV reservation: no AttributeError, and the reservation SQL ran.
    assert claim.called
    assert any("app.gmv_reservation_accepted" in s for s in sql)
    # Eligibility got the wrapper, not the raw client.
    assert spy.call_args.args[0] is service


def test_ticket_session_over_cap_returns_403_and_releases_hold(
    client: tuple[TestClient, SimpleNamespace],
) -> None:
    http, service = client
    sql: list[str] = []
    resp, claim, _, release = _post_session(
        http, _sql_recorder(sql, reject=True), expect_stop=False
    )

    assert resp.status_code == 403
    assert "organiser_gmv_cap_exceeded" in resp.text
    assert claim.called
    release.assert_called_once()  # the claimed hold is not left behind
    audits = [row for table, row in service.client.inserts if table == "audit_log"]
    assert audits and audits[0]["action"] == "organiser_t1_gmv_cap_exceeded"


def test_ticket_session_tier2_organiser_skips_gmv_reservation(
    client: tuple[TestClient, SimpleNamespace],
) -> None:
    http, service = client
    service.client.tier = 2
    sql: list[str] = []
    _post_session(http, _sql_recorder(sql, reject=True), expect_stop=True)

    assert not any("app.gmv_reservation_accepted" in s for s in sql)


def test_ticket_session_refused_while_events_coming_soon(
    client: tuple[TestClient, SimpleNamespace],
) -> None:
    """Pilot gate: a cart holding tickets cannot start checkout while events_live is OFF."""
    http, service = client
    service.client.events_live = False
    sql: list[str] = []
    response, claim, _, _ = _post_session(http, _sql_recorder(sql), expect_stop=False)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "pilot.coming_soon"
    assert not claim.called  # no ticket hold taken
    assert sql == []  # no GMV reservation
