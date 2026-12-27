from __future__ import annotations

import uuid
from collections.abc import Generator
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.errors import AppError
from app.main import create_app
from app.routers.checkout_payment import (
    ALLOWED_MOMO_RAILS,
    DEFAULT_COD_CAP_NGEWEE,
    _is_valid_payer_number,
    _normalize_payer_number,
    _validate_payment_method,
)
from fastapi.testclient import TestClient

CUSTOMER_ID = "11111111-1111-1111-1111-111111111111"
VALID_TOKEN = "valid-test-token"
COD_CAP = DEFAULT_COD_CAP_NGEWEE


def _current_user() -> CurrentUser:
    return CurrentUser(id=CUSTOMER_ID, roles=frozenset({"customer"}), token=VALID_TOKEN)


def _mock_service(
    *,
    session_id: str,
    subtotal: int,
    delivery_fee: int,
    total: int,
    cod_cap: int = COD_CAP,
    phone_confirmed: bool = True,
    contact_phone: str | None = None,
    cod_flag: bool = False,
    contact_flag: bool = True,
) -> MagicMock:
    service = MagicMock()
    service.client.auth.admin.get_user_by_id.return_value = SimpleNamespace(
        user=SimpleNamespace(
            phone="260971234567" if phone_confirmed else "",
            phone_confirmed_at="2026-01-01T00:00:00Z" if phone_confirmed else None,
        )
    )

    def table_side_effect(name: str) -> MagicMock:
        table = MagicMock()
        if name == "checkout_groups":
            select_chain = table.select.return_value.eq.return_value.eq.return_value
            chain = select_chain.maybe_single.return_value
            chain.execute.return_value = MagicMock(
                data={
                    "id": session_id,
                    "customer_id": CUSTOMER_ID,
                    "subtotal_ngwee": subtotal,
                    "delivery_fee_ngwee": delivery_fee,
                    "total_ngwee": total,
                    "status": "pending",
                    "created_at": "2099-01-01T00:00:00+00:00",
                    "contact_phone": contact_phone,
                }
            )
        elif name == "feature_flags":
            flags = {
                "cod_unverified_contact_phone": cod_flag,
                "checkout_unverified_contact_phone": contact_flag,
            }

            def _flag_chain(_col: str, name: str) -> MagicMock:
                eq = MagicMock()
                eq.maybe_single.return_value.execute.return_value = MagicMock(
                    data={"enabled": flags.get(name, False)}
                )
                return eq

            table.select.return_value.eq.side_effect = _flag_chain
        elif name == "stock_reservations":
            chain = table.select.return_value.eq.return_value.order.return_value.limit.return_value
            chain.execute.return_value = MagicMock(
                data=[{"expires_at": "2099-01-01T00:00:00+00:00"}]
            )
        elif name == "platform_config":
            chain = table.select.return_value.eq.return_value.maybe_single.return_value
            chain.execute.return_value = MagicMock(data={"value": cod_cap})
        return table

    service.client.table.side_effect = table_side_effect
    return service


@pytest.fixture(autouse=True)
def _no_open_cod_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests use mocked clients; the open-COD read has its own tests."""
    monkeypatch.setattr(
        "app.routers.checkout_payment.enforce_one_open_cod_order", lambda *a, **k: None
    )


def _client_with_service(service: MagicMock) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_current_user] = _current_user

    def _override_service() -> Generator[object, None, None]:
        yield service

    app.dependency_overrides[get_supabase_client] = _override_service
    return TestClient(app, raise_server_exceptions=False)


class TestPayerNumberValidation:
    def test_valid_mtn_number(self) -> None:
        assert _is_valid_payer_number("+260971234567") is True

    def test_valid_airtel_number(self) -> None:
        assert _is_valid_payer_number("+260971234567") is True

    def test_rejects_invalid_prefix(self) -> None:
        assert _is_valid_payer_number("+260871234567") is False

    def test_accepts_nine_digit_local_after_normalization(self) -> None:
        assert _is_valid_payer_number("971234567") is True
        assert _normalize_payer_number("971234567") == "+260971234567"


class TestPaymentMethodValidationUnit:
    def test_cod_allowed_at_cap(self) -> None:
        rail, payer = _validate_payment_method(
            method="cod",
            rail=None,
            payer_number=None,
            total_ngwee=COD_CAP,
            cod_cap_ngwee=COD_CAP,
        )
        assert rail is None
        assert payer is None

    def test_cod_rejected_one_ngwee_above_cap(self) -> None:
        with pytest.raises(AppError) as exc_info:
            _validate_payment_method(
                method="cod",
                rail=None,
                payer_number=None,
                total_ngwee=COD_CAP + 1,
                cod_cap_ngwee=COD_CAP,
            )
        assert exc_info.value.code == "checkout.cod_ineligible"
        assert exc_info.value.http_status == 422

    def test_zamtel_rail_rejected(self) -> None:
        with pytest.raises(AppError) as exc_info:
            _validate_payment_method(
                method="momo",
                rail="zamtel",
                payer_number="+260971234567",
                total_ngwee=10_000,
                cod_cap_ngwee=COD_CAP,
            )
        assert exc_info.value.code == "checkout.rail_not_allowed"

    def test_mtn_rail_accepted(self) -> None:
        rail, payer = _validate_payment_method(
            method="momo",
            rail="mtn",
            payer_number="+260961234567",
            total_ngwee=10_000,
            cod_cap_ngwee=COD_CAP,
        )
        assert rail == "mtn"
        assert payer == "+260961234567"

    def test_airtel_rail_accepted(self) -> None:
        rail, payer = _validate_payment_method(
            method="momo",
            rail="airtel",
            payer_number="+260971234567",
            total_ngwee=10_000,
            cod_cap_ngwee=COD_CAP,
        )
        assert rail == "airtel"
        assert payer == "+260971234567"

    @pytest.mark.parametrize(
        ("rail", "number", "detected"),
        [
            ("mtn", "+260971715270", "airtel"),  # order 13645793: Airtel number, MTN chosen
            ("mtn", "+260771234567", "airtel"),
            ("airtel", "+260961234567", "mtn"),
            ("airtel", "+260761234567", "mtn"),
            ("mtn", "+260951234567", "zamtel"),
            ("airtel", "+260951234567", "zamtel"),
        ],
    )
    def test_rail_must_match_number_prefix(self, rail: str, number: str, detected: str) -> None:
        with pytest.raises(AppError) as exc_info:
            _validate_payment_method(
                method="momo",
                rail=rail,
                payer_number=number,
                total_ngwee=10_000,
                cod_cap_ngwee=COD_CAP,
            )
        assert exc_info.value.code == "checkout.rail_number_mismatch"
        assert exc_info.value.http_status == 422
        assert exc_info.value.details["detected_rail"] == detected

    @pytest.mark.parametrize(
        ("rail", "number"),
        [("mtn", "961234567"), ("mtn", "260761234567"), ("airtel", "+260771234567")],
    )
    def test_matching_prefix_accepted_in_any_entry_style(self, rail: str, number: str) -> None:
        accepted_rail, _ = _validate_payment_method(
            method="momo",
            rail=rail,
            payer_number=number,
            total_ngwee=10_000,
            cod_cap_ngwee=COD_CAP,
        )
        assert accepted_rail == rail


class TestCodNeedsVerifiedPhone:
    def _post(self, method: str, *, phone_confirmed: bool, total: int = 10_000):  # type: ignore[no-untyped-def]
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _mock_service(
                session_id=session_id,
                subtotal=total,
                delivery_fee=0,
                total=total,
                phone_confirmed=phone_confirmed,
            )
        )
        body = {"session_id": session_id, "method": method}
        if method == "momo":
            body.update({"rail": "mtn", "payer_number": "+260961234567"})
        return client.post(
            "/checkout/steps/payment",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json=body,
        )

    def test_cod_refused_without_a_confirmed_phone(self) -> None:
        response = self._post("cod", phone_confirmed=False)
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "checkout.cod_requires_verified_phone"

    def test_cod_allowed_with_a_confirmed_phone(self) -> None:
        assert self._post("cod", phone_confirmed=True).status_code == 200

    def test_mobile_money_allowed_without_a_confirmed_phone(self) -> None:
        assert self._post("momo", phone_confirmed=False).status_code == 200

    def test_payment_options_hide_cod_without_a_confirmed_phone(self) -> None:
        session_id = str(uuid.uuid4())
        for confirmed, expected in ((False, False), (True, True)):
            client = _client_with_service(
                _mock_service(
                    session_id=session_id,
                    subtotal=10_000,
                    delivery_fee=0,
                    total=10_000,
                    phone_confirmed=confirmed,
                )
            )
            response = client.get(
                f"/checkout/steps/payment-options?session_id={session_id}",
                headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            )
            assert response.status_code == 200, response.text
            assert response.json()["cod_eligible"] is expected
            assert response.json()["cod_requires_verified_phone"] is (not expected)


class TestCodTypedPhonePilotRule:
    """Decision A (11 Dec): flag ON + typed contact phone allows COD without SMS."""

    def _post_cod(self, **kw: Any) -> Any:
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _mock_service(
                session_id=session_id,
                subtotal=10_000,
                delivery_fee=0,
                total=10_000,
                phone_confirmed=False,
                **kw,
            )
        )
        return client.post(
            "/checkout/steps/payment",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json={"session_id": session_id, "method": "cod"},
        )

    def _options(self, **kw: Any) -> Any:
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _mock_service(
                session_id=session_id,
                subtotal=10_000,
                delivery_fee=0,
                total=10_000,
                phone_confirmed=False,
                **kw,
            )
        )
        return client.get(
            f"/checkout/steps/payment-options?session_id={session_id}",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        )

    def test_flag_on_and_typed_phone_allows_cod(self) -> None:
        assert self._post_cod(cod_flag=True, contact_phone="+260971234567").status_code == 200
        assert (
            self._options(cod_flag=True, contact_phone="+260971234567").json()["cod_eligible"]
            is True
        )

    def test_flag_off_refuses_cod_even_with_typed_phone(self) -> None:
        response = self._post_cod(cod_flag=False, contact_phone="+260971234567")
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "checkout.cod_requires_verified_phone"
        assert (
            self._options(cod_flag=False, contact_phone="+260971234567").json()["cod_eligible"]
            is False
        )

    def test_flag_on_without_typed_phone_refuses_cod(self) -> None:
        assert self._post_cod(cod_flag=True, contact_phone=None).status_code == 422

    def test_flag_on_malformed_phone_refuses_cod(self) -> None:
        assert self._post_cod(cod_flag=True, contact_phone="0971234567").status_code == 422

    def test_contact_phone_flag_off_stops_stored_number_keeping_cod_alive(self) -> None:
        response = self._post_cod(cod_flag=True, contact_flag=False, contact_phone="+260971234567")
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "checkout.cod_requires_verified_phone"
        assert (
            self._options(cod_flag=True, contact_flag=False, contact_phone="+260971234567").json()[
                "cod_eligible"
            ]
            is False
        )

    def test_cap_boundary_on_payment_step_with_flag_on(self) -> None:
        for total, expected in ((COD_CAP, 200), (COD_CAP + 1, 422)):
            session_id = str(uuid.uuid4())
            client = _client_with_service(
                _mock_service(
                    session_id=session_id,
                    subtotal=total,
                    delivery_fee=0,
                    total=total,
                    phone_confirmed=False,
                    cod_flag=True,
                    contact_phone="+260971234567",
                )
            )
            response = client.post(
                "/checkout/steps/payment",
                headers={"Authorization": f"Bearer {VALID_TOKEN}"},
                json={"session_id": session_id, "method": "cod"},
            )
            assert response.status_code == expected, (total, response.text)

    def test_cap_still_applies_with_flag_on(self) -> None:
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _mock_service(
                session_id=session_id,
                subtotal=COD_CAP + 1,
                delivery_fee=0,
                total=COD_CAP + 1,
                phone_confirmed=False,
                cod_flag=True,
                contact_phone="+260971234567",
            )
        )
        body = client.get(
            f"/checkout/steps/payment-options?session_id={session_id}",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        ).json()
        assert body["cod_eligible"] is False


class TestPaymentMethodEndpoint:
    def test_cod_boundary_at_cap_allowed(self) -> None:
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _mock_service(
                session_id=session_id,
                subtotal=COD_CAP,
                delivery_fee=0,
                total=COD_CAP,
            )
        )
        response = client.post(
            "/checkout/steps/payment",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json={"session_id": session_id, "method": "cod"},
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["method"] == "cod"
        assert payload["total_ngwee"] == COD_CAP
        assert payload["cod_eligible"] is True

    def test_cod_boundary_one_ngwee_above_rejected(self) -> None:
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _mock_service(
                session_id=session_id,
                subtotal=COD_CAP + 1,
                delivery_fee=0,
                total=COD_CAP + 1,
            )
        )
        response = client.post(
            "/checkout/steps/payment",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json={"session_id": session_id, "method": "cod"},
        )

        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "checkout.cod_ineligible"

    def test_tampered_cod_above_cap_rejected(self) -> None:
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _mock_service(
                session_id=session_id,
                subtotal=75_000,
                delivery_fee=0,
                total=75_000,
            )
        )
        response = client.post(
            "/checkout/steps/payment",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json={"session_id": session_id, "method": "cod"},
        )

        assert response.status_code == 422
        assert response.json()["error"]["code"] == "checkout.cod_ineligible"

    def test_zamtel_rail_rejected_by_server(self) -> None:
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _mock_service(
                session_id=session_id,
                subtotal=10_000,
                delivery_fee=0,
                total=10_000,
            )
        )
        response = client.post(
            "/checkout/steps/payment",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json={
                "session_id": session_id,
                "method": "momo",
                "rail": "zamtel",
                "payer_number": "+260971234567",
            },
        )

        assert response.status_code == 422
        assert response.json()["error"]["code"] == "checkout.rail_not_allowed"

    def test_momo_mtn_accepted(self) -> None:
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _mock_service(
                session_id=session_id,
                subtotal=25_000,
                delivery_fee=0,
                total=25_000,
            )
        )
        response = client.post(
            "/checkout/steps/payment",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json={
                "session_id": session_id,
                "method": "momo",
                "rail": "mtn",
                "payer_number": "+260961234567",
            },
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["rail"] == "mtn"
        assert payload["payer_number"] == "+260961234567"

    def test_momo_airtel_number_with_mtn_rail_rejected(self) -> None:
        """Order 13645793: an Airtel number paid via MTN sat unanswered and held stock."""
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _mock_service(
                session_id=session_id,
                subtotal=25_000,
                delivery_fee=0,
                total=25_000,
            )
        )
        response = client.post(
            "/checkout/steps/payment",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json={
                "session_id": session_id,
                "method": "momo",
                "rail": "mtn",
                "payer_number": "+260971715270",
            },
        )

        assert response.status_code == 422, response.text
        error = response.json()["error"]
        assert error["code"] == "checkout.rail_number_mismatch"
        assert error["details"]["detected_rail"] == "airtel"

    def test_invalid_payer_number_rejected(self) -> None:
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _mock_service(
                session_id=session_id,
                subtotal=10_000,
                delivery_fee=0,
                total=10_000,
            )
        )
        response = client.post(
            "/checkout/steps/payment",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json={
                "session_id": session_id,
                "method": "momo",
                "rail": "mtn",
                "payer_number": "+260871234567",
            },
        )

        assert response.status_code == 422
        assert response.json()["error"]["code"] == "checkout.invalid_payer_number"

    def test_payment_options_reflects_cod_eligibility(self) -> None:
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _mock_service(
                session_id=session_id,
                subtotal=COD_CAP + 1,
                delivery_fee=0,
                total=COD_CAP + 1,
            )
        )
        response = client.get(
            f"/checkout/steps/payment-options?session_id={session_id}",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["cod_eligible"] is False
        assert payload["cod_cap_ngwee"] == COD_CAP
        assert payload["total_ngwee"] == COD_CAP + 1

    def test_tampered_disabled_rail_rejected(self) -> None:
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _mock_service(
                session_id=session_id,
                subtotal=10_000,
                delivery_fee=0,
                total=10_000,
            )
        )
        response = client.post(
            "/checkout/steps/payment",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json={
                "session_id": session_id,
                "method": "momo",
                "rail": "vodacom",
                "payer_number": "+260971234567",
            },
        )

        assert response.status_code == 422
        body = response.json()
        assert body["error"]["code"] == "checkout.rail_not_allowed"
        assert set(body["error"]["details"]["allowed_rails"]) == ALLOWED_MOMO_RAILS

    def test_card_method_accepted(self) -> None:
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _mock_service(
                session_id=session_id,
                subtotal=120_000,
                delivery_fee=0,
                total=120_000,
            )
        )
        response = client.post(
            "/checkout/steps/payment",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json={"session_id": session_id, "method": "card"},
        )

        assert response.status_code == 200
        assert response.json()["method"] == "card"

    def test_totals_read_from_session_not_recomputed(self) -> None:
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _mock_service(
                session_id=session_id,
                subtotal=30_000,
                delivery_fee=3_000,
                total=33_000,
            )
        )
        response = client.post(
            "/checkout/steps/payment",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json={"session_id": session_id, "method": "card"},
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["subtotal_ngwee"] == 30_000
        assert payload["delivery_fee_ngwee"] == 3_000
        assert payload["total_ngwee"] == 33_000

    def test_cod_cap_read_from_platform_config(self) -> None:
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _mock_service(
                session_id=session_id,
                subtotal=40_000,
                delivery_fee=0,
                total=40_000,
                cod_cap=50_000,
            )
        )
        response = client.post(
            "/checkout/steps/payment",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json={"session_id": session_id, "method": "cod"},
        )

        assert response.status_code == 200
        assert response.json()["cod_cap_ngwee"] == 50_000


def _with_ticket_holds(service: MagicMock) -> MagicMock:
    """Unified checkout: the session holds event tickets (prepaid only)."""
    base = service.client.table.side_effect

    def table_side_effect(name: str) -> MagicMock:
        if name == "checkout_ticket_holds":
            table = MagicMock()
            chain = table.select.return_value.eq.return_value.limit.return_value
            chain.execute.return_value = MagicMock(data=[{"id": str(uuid.uuid4())}])
            return table
        result: MagicMock = base(name)
        return result

    service.client.table.side_effect = table_side_effect
    return service


class TestUnifiedCheckoutTicketsAreNeverCod:
    def test_payment_options_hide_cod_when_tickets_are_in_the_checkout(self) -> None:
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _with_ticket_holds(
                _mock_service(session_id=session_id, subtotal=10_000, delivery_fee=0, total=10_000)
            )
        )
        response = client.get(
            f"/checkout/steps/payment-options?session_id={session_id}",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        # Well under the K500 cap, but tickets are prepaid only.
        assert payload["cod_eligible"] is False
        assert "cod" not in payload["available_methods"]

    def test_cod_is_refused_for_a_checkout_with_tickets(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "app.routers.checkout_payment.require_paid_tickets_live_for_group", lambda _s, _g: None
        )
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _with_ticket_holds(
                _mock_service(session_id=session_id, subtotal=10_000, delivery_fee=0, total=10_000)
            )
        )
        response = client.post(
            "/checkout/steps/payment",
            json={"session_id": session_id, "method": "cod"},
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        )
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "checkout.cod_not_allowed"

    def test_cod_within_cap_still_allowed_without_tickets(self) -> None:
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _mock_service(session_id=session_id, subtotal=10_000, delivery_fee=0, total=10_000)
        )
        response = client.get(
            f"/checkout/steps/payment-options?session_id={session_id}",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        )
        assert response.status_code == 200, response.text
        assert response.json()["cod_eligible"] is True


def test_cart_ticket_routes_require_sign_in() -> None:
    client = TestClient(create_app(), raise_server_exceptions=False)
    body = {
        "instance_id": str(uuid.uuid4()),
        "ticket_type_id": str(uuid.uuid4()),
        "qty": 1,
    }
    assert client.post("/cart/tickets", json=body).status_code == 401
    assert client.delete(f"/cart/tickets/{uuid.uuid4()}").status_code == 401


class TestOneOpenCodOrder:
    def _post(self, method: str, monkeypatch: pytest.MonkeyPatch, *, blocked: bool):  # type: ignore[no-untyped-def]
        calls: list[str] = []

        def check(client: Any, *, customer_id: str, checkout_group_id: str) -> None:
            calls.append(method)
            if blocked:
                raise AppError(
                    code="checkout.cod_open_order_limit",
                    message="open cod order",
                    http_status=422,
                    details={"message_key": "checkout.payment.codOpenOrderLimit"},
                )

        monkeypatch.setattr("app.routers.checkout_payment.enforce_one_open_cod_order", check)
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _mock_service(
                session_id=session_id,
                subtotal=10_000,
                delivery_fee=0,
                total=10_000,
                phone_confirmed=True,
            )
        )
        body = {"session_id": session_id, "method": method}
        if method == "momo":
            body.update({"rail": "mtn", "payer_number": "+260961234567"})
        response = client.post(
            "/checkout/steps/payment",
            json=body,
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        )
        return response, calls

    def test_cod_refused_early_when_an_open_cod_order_exists(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        response, calls = self._post("cod", monkeypatch, blocked=True)
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "checkout.cod_open_order_limit"
        assert calls == ["cod"]

    def test_mobile_money_is_not_checked(self, monkeypatch: pytest.MonkeyPatch) -> None:
        response, calls = self._post("momo", monkeypatch, blocked=True)
        assert response.status_code == 200, response.text
        assert calls == []


class TestTicketCheckoutNeedsEventsLive:
    def test_payment_step_is_refused_while_events_are_off(self) -> None:
        session_id = str(uuid.uuid4())
        client = _client_with_service(
            _with_ticket_holds(
                _mock_service(session_id=session_id, subtotal=10_000, delivery_fee=0, total=10_000)
            )
        )
        response = client.post(
            "/checkout/steps/payment",
            json={"session_id": session_id, "method": "cod"},
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        )
        assert response.status_code == 403, response.text
        assert response.json()["error"]["code"] == "pilot.coming_soon"
