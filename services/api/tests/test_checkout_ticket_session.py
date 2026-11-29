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

    def __init__(self) -> None:
        self.inserts: list[tuple[str, Any]] = []

    def table(self, name: str) -> Any:
        client = self

        class _T(_Query):
            def insert(self, row: Any) -> _Query:
                client.inserts.append((name, row))
                return self

        if name == "vendors":
            return _T({"id": VENDOR_ID, "status": "active", "kyc_tier": 1})
        if name == "kyc_records":
            return _T([])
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


def test_ticket_session_reserves_gmv_with_service_wrapper(
    client: tuple[TestClient, SimpleNamespace],
) -> None:
    http, service = client
    line = TicketCartLine(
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
    sql: list[str] = []

    def _run_sql(script: str, *a: Any, **k: Any) -> Any:
        sql.append(script)
        return SimpleNamespace(ok=True, error=None, rows=["0"])

    claim = MagicMock(return_value=SimpleNamespace(claimed=True, ticket_ids=["t1"]))
    ck = "app.routers.checkout."
    with (
        patch(ck + "get_user_client", return_value=MagicMock()),
        patch(ck + "_fetch_active_cart_by_user", return_value={"id": CART_ID}),
        patch(ck + "_fetch_cart_items", return_value=[]),
        patch(ck + "load_cart_ticket_lines", return_value=[line]),
        patch(ck + "require_purchasable"),
        patch(ck + "fetch_listings_for_items", return_value={}),
        patch(ck + "_rederive_line_prices", return_value=[]),
        patch(ck + "_build_line_views", return_value=[]),
        patch(ck + "price_unified", side_effect=lambda lv, tl, *a, **k: (lv, tl, None)),
        patch(ck + "_supersede_own_pending_sessions"),
        patch(ck + "get_reservation_ttl_minutes", return_value=15),
        patch("app.services.tickets.inventory.claim_ticket", claim),
        patch("app.services.cart.tickets._insert_holds"),
        patch("app.services.cart.tickets.run_sql_script", side_effect=_run_sql),
        patch("app.services.events.gmv_reservation.run_sql_script", side_effect=_run_sql),
        patch(ck + "_fetch_vendor_names", side_effect=_Stop),
        patch(ck + "_release_session_holds"),
        patch.object(eligibility, "_load_vendor_row", wraps=eligibility._load_vendor_row) as spy,
    ):
        with pytest.raises(_Stop):
            http.post("/checkout/session")

    # Past the GMV reservation: no AttributeError, and the reservation SQL ran.
    assert claim.called
    assert any("app.gmv_reservation_accepted" in s for s in sql)
    # Eligibility got the wrapper, not the raw client.
    assert spy.call_args.args[0] is service
