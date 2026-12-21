from __future__ import annotations

import json
import os
import uuid
from collections.abc import Generator
from pathlib import Path
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.errors import AppError
from app.main import create_app
from app.routers.checkout import (
    _rederive_line_prices,
    compute_group_delivery_fee_ngwee,
    resolve_delivery_zone,
)
from app.services.stock.claim import claim_reservation
from app.supabase_client import get_supabase_service_client
from fastapi.testclient import TestClient
from tests.rls.conftest import (
    PgConn,
    apply_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "demo"
CUSTOMER_ID = "11111111-1111-1111-1111-111111111111"
VENDOR_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
VENDOR_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
VALID_TOKEN = "valid-test-token"


def _load_ids() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads((FIXTURES_DIR / "ids.json").read_text()))


@pytest.fixture(scope="module")
def db() -> Generator[PgConn, None, None]:
    url = resolve_db_url()
    conn = PgConn(url)
    if not conn.run("SELECT 1").ok:
        pytest.skip(f"Postgres not reachable at {url}")
    if not schema_ready(conn):
        conn.run("DROP SCHEMA IF EXISTS public CASCADE")
        conn.run("CREATE SCHEMA public")
        conn.run("DROP SCHEMA IF EXISTS auth CASCADE")
        apply_migrations(conn)
    seed_matrix_fixtures(conn)
    yield conn


@pytest.fixture
def db_url_env(db: PgConn) -> Generator[None, None, None]:
    import os

    previous = os.environ.get("SUPABASE_DB_URL")
    os.environ["SUPABASE_DB_URL"] = db.dsn
    yield
    if previous is None:
        os.environ.pop("SUPABASE_DB_URL", None)
    else:
        os.environ["SUPABASE_DB_URL"] = previous


def _current_user() -> CurrentUser:
    return CurrentUser(id=CUSTOMER_ID, roles=frozenset({"customer"}), token=VALID_TOKEN)


def _make_client(service_override: object | None = None) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_current_user] = _current_user
    if service_override is not None:

        def _override_service() -> Generator[object, None, None]:
            yield service_override

        app.dependency_overrides[get_supabase_client] = _override_service
    # CI's disposable real-stack packet needs the original exception in its
    # private, sanitized JUnit/log artifact. Normal API/test behavior remains
    # the existing generic error response.
    isolated_diagnostics = (
        os.environ.get("CRITICAL_REAL_STACK_DIAGNOSTICS") == "1"
        and os.environ.get("CRITICAL_REAL_STACK_GROUP") == "checkout"
        and os.environ.get("SUPABASE_URL") == "http://127.0.0.1:3007"
    )
    return TestClient(app, raise_server_exceptions=isolated_diagnostics)


def _mock_profile_execute(phone: str | None) -> MagicMock:
    profile_table = MagicMock()
    row = MagicMock(data={"phone": phone})
    select_eq = profile_table.select.return_value.eq.return_value
    select_eq.maybe_single.return_value.execute.return_value = row
    # Guarded consent writes re-read the live (not soft-deleted) profile row.
    select_eq.is_.return_value.maybe_single.return_value.execute.return_value = row
    return profile_table


def _mock_cart_tables(
    cart_id: str,
    cart_items: list[dict[str, Any]],
) -> MagicMock:
    mock_client = MagicMock()

    def table_side_effect(name: str) -> MagicMock:
        table = MagicMock()
        if name == "carts":
            carts_chain = (
                table.select.return_value.eq.return_value.eq.return_value.limit.return_value
            )
            carts_chain.execute.return_value = MagicMock(
                data=[{"id": cart_id, "user_id": CUSTOMER_ID, "status": "active"}]
            )
        elif name == "cart_items":
            table.select.return_value.eq.return_value.execute.return_value = MagicMock(
                data=cart_items
            )
        elif name == "checkout_groups":
            update_chain = MagicMock()
            update_chain.eq.return_value.execute.return_value = MagicMock(data=[])
            table.update.return_value = update_chain
        return table

    mock_client.table.side_effect = table_side_effect
    return mock_client


def _require_fixture_sql(conn: PgConn, sql: str) -> None:
    result = conn.run(sql)
    assert result.ok, f"checkout fixture SQL failed ({result.sqlstate}): {result.error}"


@pytest.fixture
def owned_cart_id(db: PgConn) -> Generator[str, None, None]:
    """Remove only this case's cart so the shared customer can have one active cart."""
    cart_id = str(uuid.uuid4())
    try:
        yield cart_id
    finally:
        _require_fixture_sql(
            db,
            f"""
            BEGIN;
            DELETE FROM public.cart_items WHERE cart_id = '{cart_id}'::uuid;
            DELETE FROM public.carts
            WHERE id = '{cart_id}'::uuid AND user_id = '{CUSTOMER_ID}'::uuid;
            COMMIT;
            """,
        )


def _insert_checkout_group(
    conn: PgConn,
    *,
    session_id: str,
    idem_suffix: str,
    status: str,
) -> None:
    _require_fixture_sql(
        conn,
        f"""
        INSERT INTO public.checkout_groups (
          id, customer_id, idempotency_key,
          subtotal_ngwee, delivery_fee_ngwee, total_ngwee, status
        ) VALUES (
          '{session_id}', '{CUSTOMER_ID}', '{idem_suffix}-{session_id}',
          10000, 0, 10000, '{status}'
        );
        """,
    )


def _insert_cart_with_items(
    conn: PgConn,
    *,
    cart_id: str,
    items: list[tuple[str, int, int]],
) -> None:
    _require_fixture_sql(
        conn,
        f"""
        INSERT INTO public.carts (id, user_id, status)
        VALUES ('{cart_id}', '{CUSTOMER_ID}', 'active')
        ON CONFLICT (id) DO NOTHING;
        """,
    )
    for listing_id, qty, unit_price in items:
        item_id = str(uuid.uuid4())
        _require_fixture_sql(
            conn,
            f"""
            INSERT INTO public.cart_items (
              id, cart_id, listing_id, qty, unit_price_ngwee, wholesale
            ) VALUES (
              '{item_id}', '{cart_id}', '{listing_id}', {qty}, {unit_price}, false
            );
            """,
        )


def _insert_tracked_listing(
    conn: PgConn,
    *,
    listing_id: str,
    vendor_id: str,
    stock_qty: int,
    price_ngwee: int = 10_000,
) -> None:
    ids = _load_ids()
    _require_fixture_sql(
        conn,
        f"""
        INSERT INTO public.vendor_listings (
          id, vendor_id, product_id, price_ngwee, condition, stock_mode, stock_qty, status
        ) VALUES (
          '{listing_id}', '{vendor_id}', '{ids["products"]["phone"]}', {price_ngwee},
          'new', 'tracked', {stock_qty}, 'active'
        )
        ON CONFLICT (id) DO NOTHING;
        """,
    )


def _reservation_count(conn: PgConn, checkout_group_id: str) -> int:
    result = conn.run(
        f"""
        SELECT count(*)::text FROM public.stock_reservations
        WHERE checkout_group_id = '{checkout_group_id}';
        """
    )
    assert result.ok and result.rows
    return int(result.rows[0])


class TestCheckoutRederivesPrices:
    """B0-P02a — a checkout session is never opened on stored prices.

    Unit tests of _rederive_line_prices with a fake service client: the DB
    guard (migration 0086) closes the write path, and this closes the read
    path — checkout recomputes every line from the listing and the caller's
    CURRENT eligibility before any money number is produced.
    """

    LISTING = "20202020-2020-2020-2020-202020202020"

    @staticmethod
    def _service() -> MagicMock:
        service = MagicMock()
        chain = service.client.table.return_value.update.return_value
        chain.eq.return_value.execute.return_value = MagicMock(data=[])
        return service

    @staticmethod
    def _wholesale_listing() -> dict[str, Any]:
        return {
            "id": TestCheckoutRederivesPrices.LISTING,
            "vendor_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            "price_ngwee": 50_000,
            "wholesale": True,
            "moq": 10,
            "price_tiers": [{"min_qty": 50, "price_ngwee": 40_000}],
            "status": "active",
        }

    def _line(self, *, qty: int, price: int, wholesale: bool) -> dict[str, Any]:
        return {
            "id": "item-1",
            "listing_id": self.LISTING,
            "qty": qty,
            "unit_price_ngwee": price,
            "wholesale": wholesale,
        }

    def test_clean_cart_passes_and_writes_nothing(self) -> None:
        service = self._service()
        items = [self._line(qty=60, price=40_000, wholesale=True)]
        result = _rederive_line_prices(
            items,
            {self.LISTING: self._wholesale_listing()},
            business_eligible=True,
            service=service,
            customer_id=CUSTOMER_ID,
        )
        assert result == items
        service.client.table.assert_not_called()

    def test_suspended_buyer_with_wholesale_line_is_blocked_not_repriced(self) -> None:
        """G8.1 §3: revocation blocks; it never converts the line at retail."""
        with pytest.raises(AppError) as excinfo:
            _rederive_line_prices(
                [self._line(qty=60, price=40_000, wholesale=True)],
                {self.LISTING: self._wholesale_listing()},
                business_eligible=False,
                service=self._service(),
                customer_id=CUSTOMER_ID,
            )
        err = excinfo.value
        assert err.code == "checkout.cart_changed"
        assert err.http_status == 409
        assert err.details["conflicts"][0]["code"] == "cart.listing_unavailable"

    def test_wholesale_block_is_indistinguishable_from_absent_listing(self) -> None:
        """D36: the conflict code must not reveal that the listing exists."""
        with pytest.raises(AppError) as wholesale:
            _rederive_line_prices(
                [self._line(qty=60, price=40_000, wholesale=True)],
                {self.LISTING: self._wholesale_listing()},
                business_eligible=False,
                service=self._service(),
                customer_id=CUSTOMER_ID,
            )
        with pytest.raises(AppError) as absent:
            _rederive_line_prices(
                [self._line(qty=60, price=40_000, wholesale=True)],
                {},
                business_eligible=False,
                service=self._service(),
                customer_id=CUSTOMER_ID,
            )
        assert (
            wholesale.value.details["conflicts"][0]["code"]
            == absent.value.details["conflicts"][0]["code"]
        )

    def test_stale_tier_price_is_corrected_and_surfaced(self) -> None:
        """A line stored at the 50-unit tier whose qty no longer qualifies must
        be re-priced in storage AND reported — never silently charged."""
        service = self._service()
        with pytest.raises(AppError) as excinfo:
            _rederive_line_prices(
                # qty 20: above MOQ, below the 50-unit tier → derived price is
                # the 50_000 base, but the stored line still says 40_000.
                [self._line(qty=20, price=40_000, wholesale=True)],
                {self.LISTING: self._wholesale_listing()},
                business_eligible=True,
                service=service,
                customer_id=CUSTOMER_ID,
            )
        conflict = excinfo.value.details["conflicts"][0]
        assert conflict["code"] == "cart.price_changed"
        assert conflict["previous_unit_price_ngwee"] == 40_000
        assert conflict["current_unit_price_ngwee"] == 50_000
        assert isinstance(conflict["current_unit_price_ngwee"], int)
        # The stored line was corrected through the service client.
        service.client.table.assert_called_with("cart_items")
        update_payload = service.client.table.return_value.update.call_args[0][0]
        assert update_payload["unit_price_ngwee"] == 50_000

    def test_moq_violation_blocks_the_session(self) -> None:
        with pytest.raises(AppError) as excinfo:
            _rederive_line_prices(
                [self._line(qty=5, price=50_000, wholesale=True)],
                {self.LISTING: self._wholesale_listing()},
                business_eligible=True,
                service=self._service(),
                customer_id=CUSTOMER_ID,
            )
        assert excinfo.value.details["conflicts"][0]["code"] == "cart.moq_violation"


class TestZoneResolution:
    def test_central_lusaka_resolves_band_a(self) -> None:
        assert resolve_delivery_zone(lat=-15.4167, lng=28.2833) == "lusaka_a"

    def test_mid_ring_resolves_band_b(self) -> None:
        assert resolve_delivery_zone(lat=-15.35, lng=28.33) == "lusaka_b"

    def test_outer_ring_resolves_band_c(self) -> None:
        assert resolve_delivery_zone(lat=-15.28, lng=28.40) == "lusaka_c"

    def test_outside_zones_returns_none_pickup_only(self) -> None:
        assert resolve_delivery_zone(lat=-12.97, lng=28.63) is None
        assert resolve_delivery_zone(lat=None, lng=None, landmark="Ndola city centre") is None

    def test_landmark_fallback_for_lusaka(self) -> None:
        zone = resolve_delivery_zone(
            lat=None,
            lng=None,
            landmark="East Park Mall, Lusaka",
        )
        assert zone == "lusaka_a"


class TestFeeMath:
    def test_band_a_fee_exact(self) -> None:
        fee = compute_group_delivery_fee_ngwee(
            subtotal_ngwee=15_000,
            zone_key="lusaka_a",
            zone_fees={"lusaka_a": 3000, "lusaka_b": 4500, "lusaka_c": 6500},
            free_delivery_threshold_ngwee=20_000,
        )
        assert fee == 3000

    def test_band_b_fee_exact(self) -> None:
        fee = compute_group_delivery_fee_ngwee(
            subtotal_ngwee=15_000,
            zone_key="lusaka_b",
            zone_fees={"lusaka_a": 3000, "lusaka_b": 4500, "lusaka_c": 6500},
            free_delivery_threshold_ngwee=20_000,
        )
        assert fee == 4500

    def test_band_c_fee_exact(self) -> None:
        fee = compute_group_delivery_fee_ngwee(
            subtotal_ngwee=15_000,
            zone_key="lusaka_c",
            zone_fees={"lusaka_a": 3000, "lusaka_b": 4500, "lusaka_c": 6500},
            free_delivery_threshold_ngwee=20_000,
        )
        assert fee == 6500

    def test_retired_per_vendor_threshold_never_waives_the_fee(self) -> None:
        # Logistics phase 1: "free delivery above K200 per vendor" is switched off;
        # a stale threshold argument (or config row) must not waive the zone fee.
        for subtotal in (20_000, 20_001, 5_000_000):
            fee = compute_group_delivery_fee_ngwee(
                subtotal_ngwee=subtotal,
                zone_key="lusaka_a",
                zone_fees={"lusaka_a": 3000},
                free_delivery_threshold_ngwee=20_000,
            )
            assert fee == 3000

    def test_pickup_has_zero_fee(self) -> None:
        fee = compute_group_delivery_fee_ngwee(
            subtotal_ngwee=50_000,
            zone_key=None,
            zone_fees={"lusaka_a": 3000},
            free_delivery_threshold_ngwee=20_000,
        )
        assert fee == 0


class TestMixedDeliveryPickup:
    def test_mixed_groups_compute_separate_fees(
        self, db: PgConn, db_url_env: None, owned_cart_id: str
    ) -> None:
        listing_a = str(uuid.uuid4())
        listing_b = str(uuid.uuid4())
        _insert_tracked_listing(db, listing_id=listing_a, vendor_id=VENDOR_A, stock_qty=5)
        _insert_tracked_listing(
            db, listing_id=listing_b, vendor_id=VENDOR_B, stock_qty=5, price_ngwee=25_000
        )

        cart_id = owned_cart_id
        _insert_cart_with_items(
            db,
            cart_id=cart_id,
            items=[
                (listing_a, 1, 10_000),
                (listing_b, 1, 25_000),
            ],
        )

        session_id = str(uuid.uuid4())
        _require_fixture_sql(
            db,
            f"""
            INSERT INTO public.checkout_groups (
              id, customer_id, idempotency_key, subtotal_ngwee, delivery_fee_ngwee, total_ngwee
            ) VALUES (
              '{session_id}', '{CUSTOMER_ID}', 'mixed-{session_id}', 35000, 0, 35000
            );
            """,
        )

        cart_items = [
            {
                "id": str(uuid.uuid4()),
                "listing_id": listing_a,
                "qty": 1,
                "unit_price_ngwee": 10_000,
                "wholesale": False,
            },
            {
                "id": str(uuid.uuid4()),
                "listing_id": listing_b,
                "qty": 1,
                "unit_price_ngwee": 25_000,
                "wholesale": False,
            },
        ]

        client = _make_client(get_supabase_service_client())
        with patch("app.routers.checkout.get_user_client") as mock_user_client:
            mock_user_client.return_value = _mock_cart_tables(cart_id, cart_items)

            response = client.post(
                "/checkout/steps/fulfilment",
                headers={"Authorization": f"Bearer {VALID_TOKEN}"},
                json={
                    "session_id": session_id,
                    "address": {
                        "landmark": "Woodlands Stage 2, Lusaka",
                        "lat": -15.4167,
                        "lng": 28.2833,
                    },
                    "groups": [
                        {"vendor_id": VENDOR_A, "fulfilment": "delivery"},
                        {"vendor_id": VENDOR_B, "fulfilment": "pickup"},
                    ],
                },
            )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["delivery_fee_ngwee"] == 3000
        assert payload["subtotal_ngwee"] == 35_000
        assert payload["total_ngwee"] == 38_000
        groups = {group["vendor_id"]: group for group in payload["groups"]}
        assert groups[VENDOR_A]["delivery_fee_ngwee"] == 3000
        assert groups[VENDOR_B]["delivery_fee_ngwee"] == 0
        assert groups[VENDOR_B]["fulfilment"] == "pickup"


class _ContactFlowHelpers:
    @staticmethod
    def _auth_user(phone: str | None, confirmed: bool) -> MagicMock:
        user = MagicMock()
        user.phone = phone
        user.phone_confirmed_at = "2026-12-01T00:00:00Z" if confirmed else None
        return MagicMock(user=user)

    def _service(
        self, auth_user: MagicMock | Exception, profile_phone: str | None = None
    ) -> tuple[MagicMock, MagicMock]:
        service = MagicMock()
        profile_table = _mock_profile_execute(profile_phone)
        service.client.table.return_value = profile_table
        if isinstance(auth_user, Exception):
            service.client.auth.admin.get_user_by_id.side_effect = auth_user
        else:
            service.client.auth.admin.get_user_by_id.return_value = auth_user
        return service, profile_table

    def _post(self, service: MagicMock, body: dict[str, str]) -> Any:
        return _make_client(service).post(
            "/checkout/steps/contact",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json=body,
        )


class TestGuestOtpContactFlow(_ContactFlowHelpers):
    def test_contact_step_requires_phone_for_new_guest(self) -> None:
        service, profile_table = self._service(self._auth_user(None, False))
        missing = self._post(service, {})
        assert missing.status_code == 422
        assert missing.json()["error"]["code"] == "checkout.phone_required"
        profile_table.update.assert_not_called()

    def test_contact_step_saves_phone_after_otp(self) -> None:
        service, profile_table = self._service(self._auth_user("260971000099", True))
        response = self._post(service, {"phone": "971000099"})
        assert response.status_code == 200
        payload = response.json()
        assert payload["verified"] is True
        assert payload["phone"] == "+260971000099"
        assert payload["skipped"] is False
        profile_table.update.assert_called_once_with(
            {
                "phone": "+260971000099",
                "notif_prefs": {"whatsapp": False},
                "whatsapp_opt_in_at": None,
            }
        )

    def test_contact_step_skips_for_logged_in_with_phone(self) -> None:
        service, profile_table = self._service(
            self._auth_user("260971000001", True), profile_phone="+260971000001"
        )
        response = self._post(service, {})
        assert response.status_code == 200
        payload = response.json()
        assert payload["skipped"] is True
        assert payload["verified"] is True
        profile_table.update.assert_not_called()


class TestContactPhoneVerification(_ContactFlowHelpers):
    def test_contact_step_rejects_unverified_client_phone(self) -> None:
        # Email/Google account: no confirmed phone, so a typed number is refused.
        service, profile_table = self._service(self._auth_user(None, False))
        response = self._post(service, {"phone": "971000099"})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "checkout.phone_required"
        profile_table.update.assert_not_called()

    def test_contact_step_rejects_phone_not_yet_confirmed(self) -> None:
        # A phone-change OTP was requested but never verified.
        service, profile_table = self._service(self._auth_user("260971000099", False))
        response = self._post(service, {"phone": "971000099"})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "checkout.phone_required"
        profile_table.update.assert_not_called()

    def test_contact_step_fails_closed_when_auth_lookup_errors(self) -> None:
        service, profile_table = self._service(RuntimeError("gotrue down"))
        response = self._post(service, {"phone": "971000099"})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "checkout.phone_required"
        profile_table.update.assert_not_called()

    def test_contact_step_rejects_phone_that_differs_from_verified(self) -> None:
        service, profile_table = self._service(self._auth_user("260971000099", True))
        response = self._post(service, {"phone": "971111111"})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "checkout.phone_mismatch"
        profile_table.update.assert_not_called()

    def test_contact_step_saves_confirmed_phone_without_body(self) -> None:
        # Email account that verified a phone by OTP; client sends nothing.
        service, profile_table = self._service(self._auth_user("260971000099", True))
        response = self._post(service, {})
        assert response.status_code == 200
        assert response.json()["phone"] == "+260971000099"
        profile_table.update.assert_called_once_with(
            {
                "phone": "+260971000099",
                "notif_prefs": {"whatsapp": False},
                "whatsapp_opt_in_at": None,
            }
        )

    def test_contact_step_ignores_self_written_profile_phone(self) -> None:
        # profiles.phone is owner-writable; an unconfirmed account must not pass on it.
        service, profile_table = self._service(
            self._auth_user(None, False), profile_phone="+260971999999"
        )
        response = self._post(service, {})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "checkout.phone_required"
        profile_table.update.assert_not_called()

    def test_contact_step_overwrites_tampered_profile_phone_with_confirmed(self) -> None:
        service, profile_table = self._service(
            self._auth_user("260971000001", True), profile_phone="+260971999999"
        )
        response = self._post(service, {})
        assert response.status_code == 200
        assert response.json()["phone"] == "+260971000001"
        # The stored number was not the confirmed one, so any WhatsApp consent recorded
        # against it is cleared too (see test_checkout_phone_consent_reset.py).
        profile_table.update.assert_called_once_with(
            {
                "phone": "+260971000001",
                "notif_prefs": {"whatsapp": False},
                "whatsapp_opt_in_at": None,
            }
        )


class TestUnverifiedContactPhone(_ContactFlowHelpers):
    """Pilot flag ``checkout_unverified_contact_phone``: a contact number for calls only."""

    SESSION_ID = "99999999-9999-9999-9999-999999999999"

    def _flagged(
        self,
        auth_user: MagicMock,
        *,
        flag_on: bool,
        owns_session: bool = True,
    ) -> tuple[MagicMock, MagicMock, MagicMock]:
        service = MagicMock()
        service.client.auth.admin.get_user_by_id.return_value = auth_user
        profile_table = _mock_profile_execute(None)
        flags = MagicMock()
        flags.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = (
            MagicMock(data={"enabled": flag_on})
        )
        groups = MagicMock()
        group_chain = groups.select.return_value.eq.return_value.eq.return_value.maybe_single
        group_chain.return_value.execute.return_value = MagicMock(
            data={"id": self.SESSION_ID} if owns_session else None
        )
        tables = {"profiles": profile_table, "feature_flags": flags, "checkout_groups": groups}
        service.client.table.side_effect = lambda name: tables[name]
        return service, profile_table, groups

    def test_flag_off_still_requires_a_verified_phone(self) -> None:
        service, profile_table, groups = self._flagged(self._auth_user(None, False), flag_on=False)
        response = self._post(service, {"phone": "971000099", "session_id": self.SESSION_ID})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "checkout.phone_required"
        groups.update.assert_not_called()
        profile_table.update.assert_not_called()

    def test_flag_on_keeps_the_number_on_the_checkout_group_only(self) -> None:
        service, profile_table, groups = self._flagged(self._auth_user(None, False), flag_on=True)
        response = self._post(service, {"phone": "0971000099", "session_id": self.SESSION_ID})
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["verified"] is False
        assert payload["phone"] == "+260971000099"
        groups.update.assert_called_once_with({"contact_phone": "+260971000099"})
        profile_table.update.assert_not_called()

    def test_flag_on_rejects_a_number_that_is_not_a_zambian_mobile(self) -> None:
        service, profile_table, groups = self._flagged(self._auth_user(None, False), flag_on=True)
        response = self._post(service, {"phone": "12345", "session_id": self.SESSION_ID})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "checkout.phone_invalid"
        groups.update.assert_not_called()

    def test_flag_on_without_a_number_asks_for_one_and_says_it_is_allowed(self) -> None:
        service, profile_table, groups = self._flagged(self._auth_user(None, False), flag_on=True)
        response = self._post(service, {})
        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "checkout.phone_required"
        assert error["details"]["unverified_allowed"] is True
        groups.update.assert_not_called()

    def test_flag_off_does_not_offer_the_unverified_path(self) -> None:
        service, profile_table, groups = self._flagged(self._auth_user(None, False), flag_on=False)
        error = self._post(service, {}).json()["error"]
        assert error["code"] == "checkout.phone_required"
        assert error["details"]["unverified_allowed"] is False

    def test_flag_on_without_a_session_only_checks_the_number(self) -> None:
        # The checkout session does not exist yet at the contact step; the client
        # saves the number once it does.
        service, profile_table, groups = self._flagged(self._auth_user(None, False), flag_on=True)
        response = self._post(service, {"phone": "971000099"})
        assert response.status_code == 200
        assert response.json() == {"verified": False, "phone": "+260971000099", "skipped": False}
        groups.update.assert_not_called()
        profile_table.update.assert_not_called()

    def test_flag_on_refuses_another_customers_session(self) -> None:
        service, profile_table, groups = self._flagged(
            self._auth_user(None, False), flag_on=True, owns_session=False
        )
        response = self._post(service, {"phone": "971000099", "session_id": self.SESSION_ID})
        assert response.status_code == 404
        groups.update.assert_not_called()

    def test_flag_on_does_not_change_the_verified_path(self) -> None:
        service, profile_table, groups = self._flagged(
            self._auth_user("260971000099", True), flag_on=True
        )
        response = self._post(service, {"session_id": self.SESSION_ID})
        assert response.status_code == 200
        assert response.json()["verified"] is True
        profile_table.update.assert_called_once_with(
            {
                "phone": "+260971000099",
                "notif_prefs": {"whatsapp": False},
                "whatsapp_opt_in_at": None,
            }
        )
        groups.update.assert_not_called()


class TestContactPhoneOtp:
    def _post(
        self, monkeypatch: pytest.MonkeyPatch, outcome: tuple[int, str], phone: str = "0971000099"
    ) -> tuple[Any, MagicMock, MagicMock]:
        quota = MagicMock()
        upstream = AsyncMock(return_value=outcome)
        monkeypatch.setattr("app.routers.checkout.check_and_increment_otp_quota", quota)
        monkeypatch.setattr("app.routers.checkout._request_phone_change", upstream)
        response = _make_client(MagicMock()).post(
            "/checkout/steps/contact/phone-otp",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json={"phone": phone},
        )
        return response, quota, upstream

    def test_sends_code_after_quota_check(self, monkeypatch: pytest.MonkeyPatch) -> None:
        response, quota, upstream = self._post(monkeypatch, (200, ""))
        assert response.status_code == 200
        assert response.json() == {"sent": True, "phone": "+260971000099"}
        assert quota.call_args.kwargs["phone"] == "+260971000099"
        assert upstream.call_args.args[2] == "+260971000099"

    def test_number_used_by_another_account_is_a_clear_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        response, _, _ = self._post(monkeypatch, (422, "phone_exists"))
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "checkout.phone_taken"

    def test_quota_exhausted_never_reaches_supabase(self, monkeypatch: pytest.MonkeyPatch) -> None:
        quota = MagicMock(
            side_effect=AppError(code="rate_limited", message="slow down", http_status=429)
        )
        upstream = AsyncMock(return_value=(200, ""))
        monkeypatch.setattr("app.routers.checkout.check_and_increment_otp_quota", quota)
        monkeypatch.setattr("app.routers.checkout._request_phone_change", upstream)
        response = _make_client(MagicMock()).post(
            "/checkout/steps/contact/phone-otp",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json={"phone": "0971000099"},
        )
        assert response.status_code == 429
        upstream.assert_not_called()

    def test_rejects_non_zambian_mobile(self, monkeypatch: pytest.MonkeyPatch) -> None:
        response, quota, upstream = self._post(monkeypatch, (200, ""), phone="+441234567890")
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "checkout.phone_invalid"
        quota.assert_not_called()
        upstream.assert_not_called()

    def test_upstream_rate_limit_maps_to_429(self, monkeypatch: pytest.MonkeyPatch) -> None:
        response, _, _ = self._post(monkeypatch, (429, "over_sms_send_rate_limit"))
        assert response.status_code == 429

    def test_other_upstream_failure_is_a_502(self, monkeypatch: pytest.MonkeyPatch) -> None:
        response, _, _ = self._post(monkeypatch, (500, "unexpected_failure"))
        assert response.status_code == 502
        assert response.json()["error"]["code"] == "checkout.phone_otp_failed"


class TestReservationClaimOnSessionInit:
    def test_session_init_claims_reservations(
        self, db: PgConn, db_url_env: None, owned_cart_id: str
    ) -> None:
        listing_id = str(uuid.uuid4())
        _insert_tracked_listing(db, listing_id=listing_id, vendor_id=VENDOR_A, stock_qty=3)
        cart_id = owned_cart_id
        _insert_cart_with_items(db, cart_id=cart_id, items=[(listing_id, 2, 10_000)])

        client = _make_client()
        captured_group_ids: list[str] = []

        def fake_claim(**kwargs: object) -> object:
            group_id = str(kwargs["checkout_group_id"])
            captured_group_ids.append(group_id)
            return claim_reservation(
                listing_id=str(kwargs["listing_id"]),
                checkout_group_id=group_id,
                qty=int(str(kwargs["qty"])),
                ttl_minutes=int(str(kwargs["ttl_minutes"])),
            )

        cart_items = [
            {
                "id": str(uuid.uuid4()),
                "listing_id": listing_id,
                "qty": 2,
                "unit_price_ngwee": 10_000,
                "wholesale": False,
            }
        ]

        with (
            patch("app.routers.checkout.get_user_client") as mock_user_client,
            patch("app.routers.checkout.claim_reservation", side_effect=fake_claim),
        ):
            service = MagicMock()

            def service_table(name: str) -> MagicMock:
                table = MagicMock()
                if name == "checkout_groups":
                    insert_chain = MagicMock()

                    def insert_row(payload: dict[str, object]) -> MagicMock:
                        group_id = str(payload["id"])
                        customer_id = payload["customer_id"]
                        idem = payload["idempotency_key"]
                        subtotal = payload["subtotal_ngwee"]
                        delivery = payload["delivery_fee_ngwee"]
                        total = payload["total_ngwee"]
                        status = payload["status"]
                        _require_fixture_sql(
                            db,
                            f"""
                            INSERT INTO public.checkout_groups (
                              id, customer_id, idempotency_key,
                              subtotal_ngwee, delivery_fee_ngwee, total_ngwee, status
                            ) VALUES (
                              '{group_id}', '{customer_id}', '{idem}',
                              {subtotal}, {delivery}, {total}, '{status}'
                            );
                            """,
                        )
                        return MagicMock(execute=MagicMock(return_value=MagicMock(data=[payload])))

                    insert_chain.insert.side_effect = insert_row
                    table.insert = insert_chain.insert
                elif name == "delivery_zones":
                    table.select.return_value.eq.return_value.execute.return_value = MagicMock(
                        data=[
                            {"zone_key": "lusaka_a", "label": "Band A", "fee_ngwee": 3000},
                        ]
                    )
                elif name == "platform_config":
                    config_chain = (
                        table.select.return_value.eq.return_value.maybe_single.return_value
                    )
                    config_chain.execute.return_value = MagicMock(data={"value": 20000})
                elif name == "vendors":
                    table.select.return_value.in_.return_value.execute.return_value = MagicMock(
                        data=[{"id": VENDOR_A, "display_name": "Shop A"}]
                    )
                elif name == "vendor_locations":
                    locations_chain = table.select.return_value.in_.return_value
                    locations_chain.execute.return_value = MagicMock(data=[])
                elif name == "profiles":
                    profile_chain = (
                        table.select.return_value.eq.return_value.maybe_single.return_value
                    )
                    profile_chain.execute.return_value = MagicMock(data={"phone": "+260971000001"})
                return table

            service.client.table.side_effect = service_table
            mock_user_client.return_value = _mock_cart_tables(cart_id, cart_items)

            client = _make_client(service)
            response = client.post(
                "/checkout/session",
                headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            )

        assert response.status_code == 200, response.text
        payload = response.json()
        session_id = payload["session_id"]
        assert payload["reservation_ttl_min"] == 15
        assert len(payload["reservations"]) == 1
        assert payload["reservations"][0]["claimed"] is True
        assert session_id in captured_group_ids
        assert _reservation_count(db, session_id) == 1

        # A competing claim must reference a real checkout. The durable claim
        # identity validates that foreign key before testing stock availability.
        overflow_session_id = str(uuid.uuid4())
        _insert_checkout_group(
            db, session_id=overflow_session_id, idem_suffix="overflow", status="pending"
        )
        overflow = claim_reservation(
            listing_id=listing_id,
            checkout_group_id=overflow_session_id,
            qty=2,
            ttl_minutes=15,
        )
        assert overflow.claimed is False


class TestExpiryReturnsCartNotice:
    def test_expired_session_status_returns_notice(self, db: PgConn, db_url_env: None) -> None:
        session_id = str(uuid.uuid4())
        _insert_checkout_group(
            db,
            session_id=session_id,
            idem_suffix="exp",
            status="expired",
        )

        client = _make_client(get_supabase_service_client())
        response = client.get(
            f"/checkout/session/{session_id}",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["expired"] is True
        assert payload["redirect_notice_key"] == "checkout.checkout.reservationExpired"

    def test_fulfilment_on_expired_session_returns_410(self, db: PgConn, db_url_env: None) -> None:
        session_id = str(uuid.uuid4())
        _insert_checkout_group(
            db,
            session_id=session_id,
            idem_suffix="exp2",
            status="pending",
        )
        _require_fixture_sql(
            db,
            f"""
            INSERT INTO public.stock_reservations (
              listing_id, checkout_group_id, qty, expires_at
            ) VALUES (
              '{_load_ids()["listings"]["phone_a"]}', '{session_id}', 1,
              timezone('utc', now()) - interval '1 minute'
            );
            """,
        )

        client = _make_client(get_supabase_service_client())
        with patch("app.routers.checkout.get_user_client") as mock_user_client:
            mock_user_client.return_value = MagicMock()

            response = client.post(
                "/checkout/steps/fulfilment",
                headers={"Authorization": f"Bearer {VALID_TOKEN}"},
                json={
                    "session_id": session_id,
                    "address": {"landmark": "Woodlands"},
                    "groups": [{"vendor_id": VENDOR_A, "fulfilment": "pickup"}],
                },
            )

        assert response.status_code == 410
        error = response.json()["error"]
        assert error["code"] == "checkout.reservation_expired"
        assert error["details"]["redirect_to"] == "cart"
        assert error["details"]["notice_key"] == "checkout.checkout.reservationExpired"

    def test_outside_zone_rejects_delivery(self, db: PgConn, db_url_env: None) -> None:
        session_id = str(uuid.uuid4())
        _insert_checkout_group(
            db,
            session_id=session_id,
            idem_suffix="zone",
            status="pending",
        )
        future = "timezone('utc', now()) + interval '10 minutes'"
        listing_id = _load_ids()["listings"]["phone_a"]
        _require_fixture_sql(
            db,
            f"""
            INSERT INTO public.stock_reservations (
              listing_id, checkout_group_id, qty, expires_at
            ) VALUES ('{listing_id}', '{session_id}', 1, {future});
            """,
        )

        cart_id = str(uuid.uuid4())
        cart_items = [
            {
                "id": str(uuid.uuid4()),
                "listing_id": listing_id,
                "qty": 1,
                "unit_price_ngwee": 10_000,
                "wholesale": False,
            }
        ]
        client = _make_client(get_supabase_service_client())
        with patch("app.routers.checkout.get_user_client") as mock_user_client:
            mock_user_client.return_value = _mock_cart_tables(cart_id, cart_items)

            response = client.post(
                "/checkout/steps/fulfilment",
                headers={"Authorization": f"Bearer {VALID_TOKEN}"},
                json={
                    "session_id": session_id,
                    "address": {
                        "landmark": "Ndola city centre",
                        "lat": -12.97,
                        "lng": 28.63,
                    },
                    "groups": [{"vendor_id": VENDOR_A, "fulfilment": "delivery"}],
                },
            )

        assert response.status_code == 422
        assert response.json()["error"]["code"] == "checkout.outside_delivery_zone"
