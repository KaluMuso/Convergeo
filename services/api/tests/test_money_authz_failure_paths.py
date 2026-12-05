"""QA-1 Q1-004 (#1095): failure-path tests for three money / entry-control endpoints.

Covers ``POST /tickets/verify/override``, ``GET /returns/preview`` and
``GET /vendor/payouts/statement``. Postgres-free: the service layer is patched so
each test pins the *router's* authz, validation and isolation behaviour.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.deps import get_supabase_client
from app.errors import AppError
from app.main import create_app
from app.routers import ticket_verify
from app.routers.ticket_verify import CheckInResult
from app.services.orders.audit import SqlResult
from fastapi.testclient import TestClient

OWNER = "11111111-1111-1111-1111-111111111111"
OTHER = "22222222-2222-2222-2222-222222222222"
VENDOR_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
VENDOR_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
EVENT_ID = "e0000000-0000-0000-0000-000000000001"
INSTANCE_ID = "e1000000-0000-0000-0000-000000000001"
TICKET_ID = "f0000000-0000-0000-0000-000000000001"
ITEM_ID = "c0000000-0000-0000-0000-000000000001"
TOKENS = {"tok-owner": OWNER, "tok-other": OTHER}


@pytest.fixture
def api() -> Generator[TestClient, None, None]:
    app = create_app()
    wrapper = MagicMock()
    wrapper.client = MagicMock()
    app.dependency_overrides[get_supabase_client] = lambda: wrapper

    def _roles(user_id: str, service_client: Any) -> frozenset[str]:
        return frozenset({"vendor", "customer"}) if user_id in TOKENS.values() else frozenset()

    with (
        patch(
            "app.core.auth.verify_supabase_jwt",
            side_effect=lambda token, settings: {"sub": TOKENS[token], "exp": 9_999_999_999},
        ),
        patch("app.core.auth._load_user_roles", side_effect=_roles),
        patch("app.routers.ticket_verify.bump_rate_counter", return_value=(True, 0)),
        patch("app.routers.vendor_payouts.bump_rate_counter", return_value=(True, 0)),
        TestClient(app, raise_server_exceptions=False) as client,
    ):
        yield client


def _auth(token: str = "tok-owner") -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# --------------------------------------------------------------------------- #
# POST /tickets/verify/override
# --------------------------------------------------------------------------- #

OVERRIDE_BODY = {
    "ticket_id": TICKET_ID,
    "event_id": EVENT_ID,
    "instance_id": INSTANCE_ID,
    "reason": "  Holder lost phone, ID checked at gate  ",
}


def _checkin_result() -> CheckInResult:
    return CheckInResult(
        ticket_id=TICKET_ID,
        from_status="issued",
        to_status="checked_in",
        checked_in_at=datetime.now(UTC),
        event_id=EVENT_ID,
        instance_id=INSTANCE_ID,
        holder_name="Chanda Mwansa",
        ticket_type_name="GA",
    )


def _override_patches(role: str | None) -> Any:
    """Patch organiser lookup + team role; return the override service mock."""
    return (
        patch.object(
            ticket_verify,
            "_load_event_organiser",
            return_value={"vendor_id": VENDOR_A, "owner_user_id": OWNER},
        ),
        patch("app.services.events.teams.load_event_role", return_value=role),
    )


class TestOverrideCheckIn:
    def test_requires_authentication(self, api: TestClient) -> None:
        response = api.post("/tickets/verify/override", json=OVERRIDE_BODY)
        assert response.status_code == 401

    @pytest.mark.parametrize("role", ["door", None])
    def test_door_staff_and_strangers_cannot_override(
        self, api: TestClient, role: str | None
    ) -> None:
        load, team = _override_patches(role)
        with load, team, patch.object(ticket_verify, "override_and_check_in_ticket") as service:
            response = api.post(
                "/tickets/verify/override", headers=_auth("tok-other"), json=OVERRIDE_BODY
            )
        assert response.status_code == 403
        service.assert_not_called()

    @pytest.mark.parametrize("reason", ["", "ab", "   ", "x" * 501])
    def test_reason_length_is_enforced(self, api: TestClient, reason: str) -> None:
        load, team = _override_patches("owner")
        with load, team, patch.object(ticket_verify, "override_and_check_in_ticket") as service:
            response = api.post(
                "/tickets/verify/override",
                headers=_auth(),
                json={**OVERRIDE_BODY, "reason": reason},
            )
        assert response.status_code == 422
        service.assert_not_called()

    def test_unknown_fields_and_missing_ticket_are_rejected(self, api: TestClient) -> None:
        extra = api.post(
            "/tickets/verify/override",
            headers=_auth(),
            json={**OVERRIDE_BODY, "force": True},
        )
        missing = api.post(
            "/tickets/verify/override",
            headers=_auth(),
            json={"event_id": EVENT_ID, "reason": "valid reason"},
        )
        assert extra.status_code == 422
        assert missing.status_code == 422

    def test_rate_limited_before_any_authz_work(self, api: TestClient) -> None:
        with (
            patch("app.routers.ticket_verify.bump_rate_counter", return_value=(False, 30)),
            patch.object(ticket_verify, "_require_scanner_access") as access,
            patch.object(ticket_verify, "override_and_check_in_ticket") as service,
        ):
            response = api.post("/tickets/verify/override", headers=_auth(), json=OVERRIDE_BODY)
        assert response.status_code == 429
        access.assert_not_called()
        service.assert_not_called()

    def test_owner_override_passes_actor_and_trimmed_reason(self, api: TestClient) -> None:
        load, team = _override_patches("owner")
        with (
            load,
            team,
            patch.object(
                ticket_verify, "override_and_check_in_ticket", return_value=_checkin_result()
            ) as service,
        ):
            response = api.post("/tickets/verify/override", headers=_auth(), json=OVERRIDE_BODY)
        assert response.status_code == 200
        assert response.json()["to_status"] == "checked_in"
        kwargs = service.call_args.kwargs
        assert kwargs["actor_user_id"] == OWNER
        assert kwargs["vendor_id"] == VENDOR_A
        assert kwargs["reason"] == "Holder lost phone, ID checked at gate"
        assert kwargs["expected_event_id"] == EVENT_ID

    def test_service_refusal_surfaces_as_error_not_success(self, api: TestClient) -> None:
        load, team = _override_patches("manager")
        refusal = AppError(code="ticket_already_used", message="used", http_status=409)
        with (
            load,
            team,
            patch.object(ticket_verify, "override_and_check_in_ticket", side_effect=refusal),
        ):
            response = api.post("/tickets/verify/override", headers=_auth(), json=OVERRIDE_BODY)
        assert response.status_code == 409

    def test_audit_failure_raises_after_claim(self) -> None:
        """A failed audit insert must not be swallowed (override without trail)."""
        ticket = SimpleNamespace(event_id=EVENT_ID, ticket_id=TICKET_ID, instance_id=INSTANCE_ID)
        with (
            patch.object(ticket_verify, "_fetch_ticket_row", return_value=ticket),
            patch.object(ticket_verify, "_assert_organiser_scope"),
            patch.object(ticket_verify, "_assert_event_admits_tickets"),
            patch.object(ticket_verify, "_assert_expected_scope"),
            patch.object(ticket_verify, "_assert_paid_ticket"),
            patch.object(ticket_verify, "_assert_checkinable_status"),
            patch.object(ticket_verify, "_atomic_check_in", return_value=_checkin_result()),
            patch.object(
                ticket_verify,
                "run_sql_script",
                return_value=SqlResult(ok=False, rows=[], error="boom"),
            ),
            pytest.raises(RuntimeError, match="audit failed"),
        ):
            ticket_verify.override_and_check_in_ticket(
                ticket_id=TICKET_ID,
                vendor_id=VENDOR_A,
                actor_user_id=OWNER,
                reason="valid reason",
                expected_event_id=EVENT_ID,
                expected_instance_id=INSTANCE_ID,
            )

    def test_audit_reason_is_sql_escaped(self) -> None:
        ticket = SimpleNamespace(event_id=EVENT_ID, ticket_id=TICKET_ID, instance_id=INSTANCE_ID)
        captured: list[str] = []

        def _run(script: str) -> SqlResult:
            captured.append(script)
            return SqlResult(ok=True, rows=[])

        with (
            patch.object(ticket_verify, "_fetch_ticket_row", return_value=ticket),
            patch.object(ticket_verify, "_assert_organiser_scope"),
            patch.object(ticket_verify, "_assert_event_admits_tickets"),
            patch.object(ticket_verify, "_assert_expected_scope"),
            patch.object(ticket_verify, "_assert_paid_ticket"),
            patch.object(ticket_verify, "_assert_checkinable_status"),
            patch.object(ticket_verify, "_atomic_check_in", return_value=_checkin_result()),
            patch.object(ticket_verify, "run_sql_script", side_effect=_run),
        ):
            ticket_verify.override_and_check_in_ticket(
                ticket_id=TICKET_ID,
                vendor_id=VENDOR_A,
                actor_user_id=OWNER,
                reason="o'brien'; DROP TABLE tickets;--",
                expected_event_id=EVENT_ID,
                expected_instance_id=INSTANCE_ID,
            )
        assert "'o''brien''; DROP TABLE tickets;--'" in captured[0]


# --------------------------------------------------------------------------- #
# GET /returns/preview
# --------------------------------------------------------------------------- #

NOT_FOUND = AppError(code="order_item_not_found", message="not found", http_status=404)


class TestReturnsPreview:
    def test_requires_authentication(self, api: TestClient) -> None:
        response = api.get("/returns/preview", params={"order_item_id": ITEM_ID, "lane": 1})
        assert response.status_code == 401

    @pytest.mark.parametrize("lane", ["0", "3", "-1", "abc"])
    def test_invalid_lane_is_422(self, api: TestClient, lane: str) -> None:
        response = api.get(
            "/returns/preview",
            headers=_auth(),
            params={"order_item_id": ITEM_ID, "lane": lane},
        )
        assert response.status_code == 422

    def test_missing_order_item_id_is_422(self, api: TestClient) -> None:
        response = api.get("/returns/preview", headers=_auth(), params={"lane": 1})
        assert response.status_code == 422

    def test_lane1_foreign_item_is_404_and_leaks_nothing(self, api: TestClient) -> None:
        with (
            patch(
                "app.routers.returns.lane1_service.preview_lane1_breakdown",
                side_effect=NOT_FOUND,
            ),
            patch("app.routers.returns.assert_not_offer_gift") as gift_guard,
        ):
            response = api.get(
                "/returns/preview",
                headers=_auth("tok-other"),
                params={"order_item_id": ITEM_ID, "lane": 1},
            )
        assert response.status_code == 404
        gift_guard.assert_not_called()
        assert "order_id" not in response.text

    def test_lane1_owner_gets_breakdown_scoped_to_caller(self, api: TestClient) -> None:
        preview = {
            "order_id": "ord-1",
            "within_window": True,
            "fee_breakdown": {"refund_ngwee": 12_500},
        }
        with (
            patch(
                "app.routers.returns.lane1_service.preview_lane1_breakdown",
                return_value=preview,
            ) as service,
            patch("app.routers.returns.assert_not_offer_gift"),
        ):
            response = api.get(
                "/returns/preview",
                headers=_auth(),
                params={"order_item_id": ITEM_ID, "lane": 1},
            )
        assert response.status_code == 200
        assert response.json()["fee_breakdown"] == {"refund_ngwee": 12_500}
        assert service.call_args.kwargs["customer_id"] == OWNER

    def test_lane2_foreign_item_gets_opaque_answer(self, api: TestClient) -> None:
        lane2 = SimpleNamespace(check_eligibility=MagicMock())
        with (
            patch("app.routers.returns._try_import_lane2", return_value=lane2),
            patch(
                "app.routers.returns.lane1_service.assert_order_item_owned",
                side_effect=NOT_FOUND,
            ),
        ):
            response = api.get(
                "/returns/preview",
                headers=_auth("tok-other"),
                params={"order_item_id": ITEM_ID, "lane": 2},
            )
        body = response.json()
        assert response.status_code == 200
        assert body["lane2_eligible"] is False
        assert body["lane2_reason"] == "owner_mismatch"
        assert body["order_id"] == ""
        lane2.check_eligibility.assert_not_called()

    def test_lane2_unknown_and_foreign_are_indistinguishable(self, api: TestClient) -> None:
        eligibility = SimpleNamespace(eligible=False, reason="order_item_not_found")
        lane2 = SimpleNamespace(check_eligibility=MagicMock(return_value=eligibility))
        with (
            patch("app.routers.returns._try_import_lane2", return_value=lane2),
            patch("app.routers.returns.lane1_service.assert_order_item_owned"),
            patch("app.routers.returns.assert_not_offer_gift"),
        ):
            response = api.get(
                "/returns/preview",
                headers=_auth(),
                params={"order_item_id": ITEM_ID, "lane": 2},
            )
        assert response.json()["lane2_reason"] == "owner_mismatch"
        assert response.json()["order_id"] == ""

    def test_lane2_ineligible_listing_fails_closed(self, api: TestClient) -> None:
        lane2 = SimpleNamespace(
            check_eligibility=MagicMock(
                side_effect=AppError(code="x", message="x", http_status=409)
            )
        )
        with (
            patch("app.routers.returns._try_import_lane2", return_value=lane2),
            patch("app.routers.returns.lane1_service.assert_order_item_owned"),
            patch("app.routers.returns.assert_not_offer_gift"),
        ):
            response = api.get(
                "/returns/preview",
                headers=_auth(),
                params={"order_item_id": ITEM_ID, "lane": 2},
            )
        body = response.json()
        assert body["lane2_eligible"] is False
        assert body["lane2_reason"] == "listing_not_returnable"

    def test_lane2_missing_module_fails_closed(self, api: TestClient) -> None:
        with patch("app.routers.returns._try_import_lane2", return_value=None):
            response = api.get(
                "/returns/preview",
                headers=_auth(),
                params={"order_item_id": ITEM_ID, "lane": 2},
            )
        assert response.status_code == 200
        assert response.json()["lane2_eligible"] is False
        assert response.json()["lane2_reason"] == "lane2_unavailable"


# --------------------------------------------------------------------------- #
# GET /vendor/payouts/statement
# --------------------------------------------------------------------------- #


def _vendor_for(owner_id: str) -> dict[str, str]:
    return {"id": VENDOR_A if owner_id == OWNER else VENDOR_B, "owner_user_id": owner_id}


class TestVendorPayoutStatement:
    def _get(self, api: TestClient, token: str, **params: str) -> Any:
        with (
            patch(
                "app.routers.vendor_payouts._load_vendor_for_owner",
                side_effect=lambda client, owner_id: _vendor_for(owner_id),
            ),
            patch("app.routers.vendor_payouts.run_sql_script") as run_sql,
        ):
            run_sql.return_value = SqlResult(
                ok=True, rows=["2026-07-05T10:00:00+00:00|release_to_vendor|ord-1||50000"]
            )
            response = api.get(
                "/vendor/payouts/statement",
                headers=_auth(token),
                params={"month": "2026-07", **params},
            )
        return response, run_sql

    def test_requires_authentication(self, api: TestClient) -> None:
        response = api.get("/vendor/payouts/statement", params={"month": "2026-07"})
        assert response.status_code == 401

    def test_non_vendor_is_forbidden(self, api: TestClient) -> None:
        with patch("app.core.auth._load_user_roles", return_value=frozenset({"customer"})):
            response = api.get(
                "/vendor/payouts/statement", headers=_auth(), params={"month": "2026-07"}
            )
        assert response.status_code == 403

    @pytest.mark.parametrize("month", ["2026-7", "26-07", "2026/07", "abcd-ef", "2026-07-01", ""])
    def test_malformed_month_is_422(self, api: TestClient, month: str) -> None:
        response, run_sql = self._get(api, "tok-owner", month=month)
        # query param order: explicit override wins over the default in _get
        assert response.status_code == 422
        run_sql.assert_not_called()

    @pytest.mark.parametrize("month", ["2026-00", "2026-13"])
    def test_impossible_month_is_400(self, api: TestClient, month: str) -> None:
        response, run_sql = self._get(api, "tok-owner", month=month)
        assert response.status_code == 400
        run_sql.assert_not_called()

    def test_statement_is_scoped_to_the_caller_vendor_only(self, api: TestClient) -> None:
        response_a, sql_a = self._get(api, "tok-owner")
        response_b, sql_b = self._get(api, "tok-other")
        assert response_a.status_code == response_b.status_code == 200
        script_a = sql_a.call_args.args[0]
        script_b = sql_b.call_args.args[0]
        assert VENDOR_A in script_a and VENDOR_B not in script_a
        assert VENDOR_B in script_b and VENDOR_A not in script_b

    def test_vendor_id_query_param_cannot_select_another_vendor(self, api: TestClient) -> None:
        response, run_sql = self._get(api, "tok-owner", vendor_id=VENDOR_B)
        assert response.status_code == 200
        script = run_sql.call_args.args[0]
        assert VENDOR_B not in script
        assert VENDOR_A in script

    def test_rate_limited_statement_does_not_query_ledger(self, api: TestClient) -> None:
        with (
            patch(
                "app.routers.vendor_payouts._load_vendor_for_owner",
                return_value=_vendor_for(OWNER),
            ),
            patch("app.routers.vendor_payouts.bump_rate_counter", return_value=(False, 12)),
            patch("app.routers.vendor_payouts.run_sql_script") as run_sql,
        ):
            response = api.get(
                "/vendor/payouts/statement", headers=_auth(), params={"month": "2026-07"}
            )
        assert response.status_code == 429
        run_sql.assert_not_called()

    def test_ledger_failure_is_500_with_no_partial_csv(self, api: TestClient) -> None:
        with (
            patch(
                "app.routers.vendor_payouts._load_vendor_for_owner",
                return_value=_vendor_for(OWNER),
            ),
            patch(
                "app.routers.vendor_payouts.run_sql_script",
                return_value=SqlResult(ok=False, rows=[], error="db down"),
            ),
        ):
            response = api.get(
                "/vendor/payouts/statement", headers=_auth(), params={"month": "2026-07"}
            )
        assert response.status_code == 500
        assert "text/csv" not in response.headers.get("content-type", "")

    def test_success_returns_csv_attachment(self, api: TestClient) -> None:
        response, _ = self._get(api, "tok-owner")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/csv")
        assert "payout-statement-2026-07.csv" in response.headers["content-disposition"]
        lines = response.text.strip().splitlines()
        assert lines[0] == "date,kind,order_id,payout_id,amount_ngwee"
        assert lines[1].endswith(",50000")
