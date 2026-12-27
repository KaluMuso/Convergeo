from __future__ import annotations

import concurrent.futures
import json
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.deps import get_supabase_client
from app.errors import AppError
from app.main import create_app
from app.routers.ticket_verify import (
    BatchScanItem,
    _load_event_organiser,
    _require_scanner_access,
    build_qr_code,
    current_window,
    hash_ticket_pin,
    verify_and_check_in_ticket,
    verify_batch_scans,
    verify_ticket_pin,
    window_sig,
)
from app.services.events.teams import SCAN_ROLES
from app.services.tickets.purchase import (
    add_ticket_to_checkout,
    issue_tickets_for_paid_order,
)
from app.services.tickets.qr import extract_pin_for_holder, seal_pin_storage
from fastapi.testclient import TestClient
from tests.rls.conftest import (
    PgConn,
    apply_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
GOLDENS_PATH = FIXTURES_DIR / "qr_window_goldens.json"

CUSTOMER_A = "11111111-1111-1111-1111-111111111111"
VENDOR_B_OWNER = "44444444-4444-4444-4444-444444444444"
SHOP_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
SHOP_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
TOKEN_B = "vendor-b-token"
FESTIVAL_INSTANCE = "e1000000-0000-0000-0000-000000000001"
FESTIVAL_EVENT = "e0000000-0000-0000-0000-000000000001"
GA_TICKET_TYPE = "e2000000-0000-0000-0000-000000000001"


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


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


def _mock_auth(monkeypatch: pytest.MonkeyPatch, user_id: str) -> None:
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": user_id, "exp": 9_999_999_999},
    )
    monkeypatch.setattr(
        "app.core.auth._load_user_roles",
        lambda uid, service_client: frozenset({"vendor"}),
    )


def _insert_ticket(
    conn: PgConn,
    *,
    ticket_id: str,
    instance_id: str = FESTIVAL_INSTANCE,
    ticket_type_id: str = GA_TICKET_TYPE,
    holder_user_id: str = CUSTOMER_A,
    status: str = "issued",
    qr_secret: str = "ticket-secret-abc",
    pin: str = "123456",
    order_item_id: str | None = None,
    holder_name: str = "Chanda Mwansa",
) -> str:
    item_id = order_item_id or str(uuid.uuid4())
    if order_item_id is None:
        order_id = str(uuid.uuid4())
        group_id = str(uuid.uuid4())
        conn.run(
            f"""
            INSERT INTO public.checkout_groups (
              id, customer_id, idempotency_key, subtotal_ngwee, delivery_fee_ngwee,
              total_ngwee, status
            ) VALUES (
              '{group_id}', '{CUSTOMER_A}', 'verify-{ticket_id[:8]}', 0, 0, 0, 'completed'
            );
            INSERT INTO public.orders (
              id, checkout_group_id, vendor_id, customer_id, status, fulfilment,
              delivery_fee_ngwee, cod, commission_snapshot
            ) VALUES (
              '{order_id}', '{group_id}', '{SHOP_B}', '{CUSTOMER_A}', 'completed', 'pickup',
              0, false, '{{}}'::jsonb
            );
            INSERT INTO public.order_items (
              id, order_id, item_kind, qty, unit_price_ngwee, title_snapshot
            ) VALUES (
              '{item_id}', '{order_id}', 'ticket', 1, 1000, 'Verify fixture'
            );
            INSERT INTO public.order_item_tickets (order_item_id, ticket_type_id, instance_id)
            VALUES ('{item_id}', '{ticket_type_id}', '{instance_id}');
            """
        )
    pin_hash = hash_ticket_pin(pin=pin, ticket_id=ticket_id)
    checked_sql = "timezone('utc', now())" if status == "checked_in" else "NULL"
    conn.run(
        f"""
        INSERT INTO public.tickets (
          id, instance_id, ticket_type_id, holder_user_id, status,
          qr_secret, pin_hash, checked_in_at, order_item_id, holder_name
        ) VALUES (
          '{ticket_id}', '{instance_id}', '{ticket_type_id}', '{holder_user_id}',
          '{status}', {_sql_literal(qr_secret)}, {_sql_literal(pin_hash)}, {checked_sql},
          '{item_id}', {_sql_literal(holder_name)}
        )
        ON CONFLICT (id) DO UPDATE
          SET status = EXCLUDED.status,
              qr_secret = EXCLUDED.qr_secret,
              pin_hash = EXCLUDED.pin_hash,
              checked_in_at = EXCLUDED.checked_in_at,
              order_item_id = EXCLUDED.order_item_id,
              holder_name = EXCLUDED.holder_name;
        """
    )
    return ticket_id


def _ticket_status(conn: PgConn, ticket_id: str) -> str:
    result = conn.run(f"SELECT status FROM public.tickets WHERE id = '{ticket_id}';")
    assert result.ok and result.rows
    return result.rows[0]


def _ticket_checked_in(conn: PgConn, ticket_id: str) -> bool:
    result = conn.run(
        f"SELECT checked_in_at IS NOT NULL FROM public.tickets WHERE id = '{ticket_id}';"
    )
    assert result.ok and result.rows
    return result.rows[0] == "t"


@pytest.mark.usefixtures("db", "db_url_env")
class TestTicketVerifyWindowMatrix:
    def test_window_matrix_offsets(self, db: PgConn) -> None:
        now = datetime(2026, 7, 10, 12, 30, 0, tzinfo=UTC)
        base_window = current_window(now)
        secret = "window-matrix-secret"

        for offset in (0, -1, 1):
            ticket_id = str(uuid.uuid4())
            _insert_ticket(db, ticket_id=ticket_id, qr_secret=secret)
            code = build_qr_code(
                ticket_id=ticket_id,
                ticket_secret=secret,
                window=base_window + offset,
            )
            result = verify_and_check_in_ticket(
                ticket_id=ticket_id,
                vendor_id=SHOP_B,
                code=code,
                now=now,
            )
            assert result.to_status == "checked_in"

        for offset in (-2, 2):
            ticket_id = str(uuid.uuid4())
            _insert_ticket(db, ticket_id=ticket_id, qr_secret=secret)
            code = build_qr_code(
                ticket_id=ticket_id,
                ticket_secret=secret,
                window=base_window + offset,
            )
            with pytest.raises(AppError) as exc:
                verify_and_check_in_ticket(
                    ticket_id=ticket_id,
                    vendor_id=SHOP_B,
                    code=code,
                    now=now,
                )
            assert exc.value.code == "ticket_qr_stale"

    def test_shared_goldens_if_present(self, db: PgConn) -> None:
        if not GOLDENS_PATH.is_file():
            pytest.skip("TODO(M10-P04): qr_window_goldens.json not yet created")

        payload = json.loads(GOLDENS_PATH.read_text())
        vectors = payload.get("vectors", payload)
        reference_now = payload.get("reference_now", "2026-07-10T12:00:00+00:00")
        now = datetime.fromisoformat(reference_now)
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)

        for entry in vectors:
            ticket_id = str(uuid.uuid4())
            secret = entry["secret"]
            window = int(entry["window"])
            assert window_sig(secret, window) == entry["code"]
            _insert_ticket(db, ticket_id=ticket_id, qr_secret=secret)
            computed = build_qr_code(ticket_id=ticket_id, ticket_secret=secret, window=window)
            assert computed.endswith(f":{entry['code']}")

            result = verify_and_check_in_ticket(
                ticket_id=ticket_id,
                vendor_id=SHOP_B,
                code=computed,
                now=datetime.fromtimestamp(window * 60, tz=UTC),
            )
            assert result.to_status == "checked_in"


@pytest.mark.usefixtures("db", "db_url_env")
class TestTicketVerifyRace:
    def test_concurrent_verify_exactly_one_check_in(self, db: PgConn) -> None:
        ticket_id = str(uuid.uuid4())
        secret = "race-secret"
        _insert_ticket(db, ticket_id=ticket_id, qr_secret=secret)
        now = datetime(2026, 7, 10, 12, 0, 0, tzinfo=UTC)
        code = build_qr_code(
            ticket_id=ticket_id,
            ticket_secret=secret,
            window=current_window(now),
        )

        def attempt() -> str:
            try:
                verify_and_check_in_ticket(
                    ticket_id=ticket_id,
                    vendor_id=SHOP_B,
                    code=code,
                    now=now,
                )
                return "ok"
            except AppError as exc:
                return exc.code

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            futures = (executor.submit(attempt), executor.submit(attempt))
            results = [future.result() for future in futures]

        assert results.count("ok") == 1
        assert results.count("ticket_already_checked_in") == 1
        assert _ticket_status(db, ticket_id) == "checked_in"
        assert _ticket_checked_in(db, ticket_id)


@pytest.mark.usefixtures("db", "db_url_env")
class TestTicketVerifyBatch:
    def test_earliest_scanned_at_wins_and_later_duplicate(self, db: PgConn) -> None:
        ticket_id = str(uuid.uuid4())
        secret = "batch-secret"
        _insert_ticket(db, ticket_id=ticket_id, qr_secret=secret)
        now = datetime(2026, 7, 10, 12, 0, 0, tzinfo=UTC)
        code = build_qr_code(
            ticket_id=ticket_id,
            ticket_secret=secret,
            window=current_window(now),
        )
        earlier = now - timedelta(seconds=30)
        later = now + timedelta(seconds=30)

        results = verify_batch_scans(
            scans=[
                BatchScanItem(ticket_id=ticket_id, code=code, scanned_at=later),
                BatchScanItem(ticket_id=ticket_id, code=code, scanned_at=earlier),
            ],
            vendor_id=SHOP_B,
            now=now,
            expected_event_id=FESTIVAL_EVENT,
            expected_instance_id=FESTIVAL_INSTANCE,
        )

        assert results[0].outcome == "duplicate"
        assert results[0].error_code == "ticket_duplicate_scan"
        assert results[1].outcome == "checked_in"
        assert results[1].event_id == FESTIVAL_EVENT
        assert results[1].instance_id == FESTIVAL_INSTANCE
        assert results[1].holder_name == "Chanda Mwansa"
        assert results[1].ticket_type_name
        assert _ticket_status(db, ticket_id) == "checked_in"

    def test_batch_replay_is_idempotent(self, db: PgConn) -> None:
        ticket_id = str(uuid.uuid4())
        secret = "replay-secret"
        _insert_ticket(db, ticket_id=ticket_id, qr_secret=secret)
        now = datetime(2026, 7, 10, 12, 0, 0, tzinfo=UTC)
        code = build_qr_code(
            ticket_id=ticket_id,
            ticket_secret=secret,
            window=current_window(now),
        )
        scans = [
            BatchScanItem(
                ticket_id=ticket_id,
                code=code,
                scanned_at=now - timedelta(seconds=5),
            ),
            BatchScanItem(
                ticket_id=ticket_id,
                code=code,
                scanned_at=now + timedelta(seconds=5),
            ),
        ]

        first = verify_batch_scans(scans=scans, vendor_id=SHOP_B, now=now)
        second = verify_batch_scans(scans=scans, vendor_id=SHOP_B, now=now)

        assert first[0].outcome == "checked_in"
        assert first[1].outcome == "duplicate"
        assert second[0].outcome == "already_checked_in"
        assert second[1].outcome == "duplicate"
        assert _ticket_status(db, ticket_id) == "checked_in"


@pytest.mark.usefixtures("db", "db_url_env")
class TestTicketVerifyBatchOffline:
    """Scans made with no signal and sent when the phone reconnects."""

    SCANNED_AT = datetime(2026, 7, 10, 12, 0, 0, tzinfo=UTC)

    def _scan(
        self,
        db: PgConn,
        *,
        secret: str = "offline-secret",
        code_at: datetime | None = None,
        scanned_at: datetime | None = None,
    ) -> BatchScanItem:
        ticket_id = str(uuid.uuid4())
        _insert_ticket(db, ticket_id=ticket_id, qr_secret="offline-secret")
        return BatchScanItem(
            ticket_id=ticket_id,
            code=build_qr_code(
                ticket_id=ticket_id,
                ticket_secret=secret,
                window=current_window(code_at or self.SCANNED_AT),
            ),
            scanned_at=scanned_at or self.SCANNED_AT,
        )

    def _verify(self, scans: list[BatchScanItem], *, synced_after: timedelta) -> list[Any]:
        return verify_batch_scans(
            scans=scans,
            vendor_id=SHOP_B,
            now=self.SCANNED_AT + synced_after,
            expected_event_id=FESTIVAL_EVENT,
            expected_instance_id=FESTIVAL_INSTANCE,
        )

    def test_scan_synced_hours_later_is_checked_in(self, db: PgConn) -> None:
        scan = self._scan(db)
        [result] = self._verify([scan], synced_after=timedelta(hours=5))
        assert result.outcome == "checked_in"
        assert _ticket_status(db, scan.ticket_id) == "checked_in"

    def test_code_from_another_time_is_still_stale(self, db: PgConn) -> None:
        scan = self._scan(db, code_at=self.SCANNED_AT - timedelta(minutes=10))
        [result] = self._verify([scan], synced_after=timedelta(hours=5))
        assert (result.outcome, result.error_code) == ("rejected", "ticket_qr_stale")
        assert _ticket_status(db, scan.ticket_id) == "issued"

    def test_forged_code_is_rejected(self, db: PgConn) -> None:
        scan = self._scan(db, secret="some-other-secret")
        [result] = self._verify([scan], synced_after=timedelta(hours=5))
        assert (result.outcome, result.error_code) == ("rejected", "ticket_invalid_code")
        assert _ticket_status(db, scan.ticket_id) == "issued"

    @pytest.mark.parametrize("synced_after", [timedelta(hours=49), timedelta(minutes=-10)])
    def test_implausible_scan_time_is_rejected(self, db: PgConn, synced_after: timedelta) -> None:
        scan = self._scan(db)
        [result] = self._verify([scan], synced_after=synced_after)
        assert (result.outcome, result.error_code) == ("rejected", "ticket_scan_time_invalid")
        assert _ticket_status(db, scan.ticket_id) == "issued"

    def test_unknown_and_malformed_tickets_do_not_block_the_rest(self, db: PgConn) -> None:
        good = self._scan(db)
        unknown = good.model_copy(update={"ticket_id": str(uuid.uuid4())})
        malformed = good.model_copy(update={"ticket_id": "not-a-ticket"})
        results = self._verify([unknown, malformed, good], synced_after=timedelta(hours=1))
        assert [result.outcome for result in results] == ["rejected", "rejected", "checked_in"]
        assert [result.error_code for result in results[:2]] == ["not_found", "not_found"]

    def test_another_organisers_ticket_is_refused(self, db: PgConn) -> None:
        good = self._scan(db)
        results = verify_batch_scans(
            scans=[good], vendor_id=SHOP_A, now=self.SCANNED_AT + timedelta(hours=1)
        )
        assert [(r.outcome, r.error_code) for r in results] == [("rejected", "forbidden")]
        assert _ticket_status(db, good.ticket_id) == "issued"

    def test_unknown_ticket_does_not_block_the_rest(self, db: PgConn) -> None:
        good = self._scan(db)
        unknown = good.model_copy(update={"ticket_id": str(uuid.uuid4())})
        results = self._verify([unknown, good], synced_after=timedelta(hours=1))
        assert [result.outcome for result in results] == ["rejected", "checked_in"]

    def test_bad_first_scan_does_not_use_up_the_ticket(self, db: PgConn) -> None:
        good = self._scan(db)
        bad = good.model_copy(
            update={
                "code": f"{good.ticket_id}:{current_window(self.SCANNED_AT)}:0000000000000000",
                "scanned_at": self.SCANNED_AT - timedelta(seconds=5),
            }
        )
        results = self._verify([bad, good], synced_after=timedelta(hours=1))
        assert [result.outcome for result in results] == ["rejected", "checked_in"]

    def test_only_one_pin_per_ticket_is_tried_in_a_batch(self, db: PgConn) -> None:
        ticket_id = str(uuid.uuid4())
        _insert_ticket(db, ticket_id=ticket_id, pin="123456")
        scans = [
            BatchScanItem(ticket_id=written_as, pin=pin, scanned_at=self.SCANNED_AT)
            for written_as, pin in (
                (ticket_id, "000000"),
                (ticket_id, "123456"),
                (ticket_id.upper(), "123456"),
            )
        ]
        results = self._verify(scans, synced_after=timedelta(0))
        assert [result.outcome for result in results] == ["rejected", "duplicate", "duplicate"]
        assert _ticket_status(db, ticket_id) == "issued"


@pytest.mark.usefixtures("db", "db_url_env")
class TestTicketVerifyAuthzAndStatus:
    def test_wrong_event_and_instance_are_rejected(self, db: PgConn) -> None:
        ticket_id = str(uuid.uuid4())
        secret = "wrong-event-secret"
        _insert_ticket(db, ticket_id=ticket_id, qr_secret=secret)
        now = datetime(2026, 7, 10, 12, 0, 0, tzinfo=UTC)
        code = build_qr_code(
            ticket_id=ticket_id,
            ticket_secret=secret,
            window=current_window(now),
        )

        with pytest.raises(AppError) as event_exc:
            verify_and_check_in_ticket(
                ticket_id=ticket_id,
                vendor_id=SHOP_B,
                code=code,
                now=now,
                expected_event_id=str(uuid.uuid4()),
            )
        assert event_exc.value.code == "ticket_wrong_event"

        with pytest.raises(AppError) as instance_exc:
            verify_and_check_in_ticket(
                ticket_id=ticket_id,
                vendor_id=SHOP_B,
                code=code,
                now=now,
                expected_event_id=FESTIVAL_EVENT,
                expected_instance_id=str(uuid.uuid4()),
            )
        assert instance_exc.value.code == "ticket_wrong_instance"
        assert _ticket_status(db, ticket_id) == "issued"

    def test_event_unpublished_between_validation_and_claim_still_admits(
        self,
        db: PgConn,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Founder policy: unpublishing (back to draft) keeps sold tickets valid."""
        from app.routers import ticket_verify as ticket_verify_router

        fixture = _insert_event_with_ticket_type(db)
        ticket_id = str(uuid.uuid4())
        secret = "publish-race-secret"
        _insert_ticket(
            db,
            ticket_id=ticket_id,
            instance_id=fixture["instance_id"],
            ticket_type_id=fixture["ticket_type_id"],
            qr_secret=secret,
        )
        now = datetime(2026, 7, 10, 12, 0, 0, tzinfo=UTC)
        code = build_qr_code(
            ticket_id=ticket_id,
            ticket_secret=secret,
            window=current_window(now),
        )
        original_validate = ticket_verify_router._validate_qr_credentials

        def validate_then_unpublish(**kwargs: Any) -> None:
            original_validate(**kwargs)
            result = db.run(
                f"UPDATE public.events SET status = 'draft' WHERE id = '{fixture['event_id']}';"
            )
            assert result.ok

        monkeypatch.setattr(
            ticket_verify_router,
            "_validate_qr_credentials",
            validate_then_unpublish,
        )

        result = verify_and_check_in_ticket(
            ticket_id=ticket_id,
            vendor_id=SHOP_B,
            code=code,
            now=now,
            expected_event_id=fixture["event_id"],
            expected_instance_id=fixture["instance_id"],
        )
        assert result.to_status == "checked_in"
        assert _ticket_status(db, ticket_id) == "checked_in"

    def test_unpublished_event_admits_already_sold_ticket(self, db: PgConn) -> None:
        fixture = _insert_event_with_ticket_type(db)
        ticket_id = str(uuid.uuid4())
        secret = "unpublished-secret"
        _insert_ticket(
            db,
            ticket_id=ticket_id,
            instance_id=fixture["instance_id"],
            ticket_type_id=fixture["ticket_type_id"],
            qr_secret=secret,
        )
        assert db.run(
            f"UPDATE public.events SET status = 'draft' WHERE id = '{fixture['event_id']}';"
        ).ok
        now = datetime(2026, 7, 10, 12, 0, 0, tzinfo=UTC)
        code = build_qr_code(ticket_id=ticket_id, ticket_secret=secret, window=current_window(now))
        result = verify_and_check_in_ticket(
            ticket_id=ticket_id, vendor_id=SHOP_B, code=code, now=now
        )
        assert result.to_status == "checked_in"

    def test_cancelled_event_refuses_ticket(self, db: PgConn) -> None:
        fixture = _insert_event_with_ticket_type(db)
        ticket_id = str(uuid.uuid4())
        secret = "cancelled-secret"
        _insert_ticket(
            db,
            ticket_id=ticket_id,
            instance_id=fixture["instance_id"],
            ticket_type_id=fixture["ticket_type_id"],
            qr_secret=secret,
        )
        assert db.run(
            f"UPDATE public.events SET status = 'cancelled' WHERE id = '{fixture['event_id']}';"
        ).ok
        now = datetime(2026, 7, 10, 12, 0, 0, tzinfo=UTC)
        code = build_qr_code(ticket_id=ticket_id, ticket_secret=secret, window=current_window(now))
        with pytest.raises(AppError) as exc:
            verify_and_check_in_ticket(ticket_id=ticket_id, vendor_id=SHOP_B, code=code, now=now)
        assert exc.value.code == "tickets.event_cancelled"
        assert _ticket_status(db, ticket_id) != "checked_in"

    def test_event_cancelled_between_validation_and_claim_is_rejected(
        self,
        db: PgConn,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from app.routers import ticket_verify as ticket_verify_router

        fixture = _insert_event_with_ticket_type(db)
        ticket_id = str(uuid.uuid4())
        secret = "cancel-race-secret"
        _insert_ticket(
            db,
            ticket_id=ticket_id,
            instance_id=fixture["instance_id"],
            ticket_type_id=fixture["ticket_type_id"],
            qr_secret=secret,
        )
        now = datetime(2026, 7, 10, 12, 0, 0, tzinfo=UTC)
        code = build_qr_code(ticket_id=ticket_id, ticket_secret=secret, window=current_window(now))
        original_validate = ticket_verify_router._validate_qr_credentials

        def validate_then_cancel(**kwargs: Any) -> None:
            original_validate(**kwargs)
            assert db.run(
                f"UPDATE public.events SET status = 'cancelled' WHERE id = '{fixture['event_id']}';"
            ).ok

        monkeypatch.setattr(ticket_verify_router, "_validate_qr_credentials", validate_then_cancel)
        with pytest.raises(AppError) as exc:
            verify_and_check_in_ticket(ticket_id=ticket_id, vendor_id=SHOP_B, code=code, now=now)
        assert exc.value.code == "tickets.event_cancelled"
        assert _ticket_status(db, ticket_id) != "checked_in"

    def test_cross_organiser_denied(self, db: PgConn) -> None:
        ticket_id = str(uuid.uuid4())
        secret = "authz-secret"
        _insert_ticket(db, ticket_id=ticket_id, qr_secret=secret)
        now = datetime(2026, 7, 10, 12, 0, 0, tzinfo=UTC)
        code = build_qr_code(
            ticket_id=ticket_id,
            ticket_secret=secret,
            window=current_window(now),
        )

        with pytest.raises(AppError) as exc:
            verify_and_check_in_ticket(
                ticket_id=ticket_id,
                vendor_id=SHOP_A,
                code=code,
                now=now,
            )
        assert exc.value.http_status == 403
        assert _ticket_status(db, ticket_id) == "issued"

    def test_void_and_transferred_rejected(self, db: PgConn) -> None:
        now = datetime(2026, 7, 10, 12, 0, 0, tzinfo=UTC)
        secret = "status-secret"

        void_id = str(uuid.uuid4())
        _insert_ticket(db, ticket_id=void_id, qr_secret=secret, status="void")
        void_code = build_qr_code(
            ticket_id=void_id,
            ticket_secret=secret,
            window=current_window(now),
        )
        with pytest.raises(AppError) as void_exc:
            verify_and_check_in_ticket(
                ticket_id=void_id,
                vendor_id=SHOP_B,
                code=void_code,
                now=now,
            )
        assert void_exc.value.code == "ticket_void"

        transferred_id = str(uuid.uuid4())
        _insert_ticket(db, ticket_id=transferred_id, qr_secret=secret, status="transferred")
        transferred_code = build_qr_code(
            ticket_id=transferred_id,
            ticket_secret=secret,
            window=current_window(now),
        )
        with pytest.raises(AppError) as transferred_exc:
            verify_and_check_in_ticket(
                ticket_id=transferred_id,
                vendor_id=SHOP_B,
                code=transferred_code,
                now=now,
            )
        assert transferred_exc.value.code == "ticket_transferred"

    def test_pin_fallback_checks_in(self, db: PgConn) -> None:
        ticket_id = str(uuid.uuid4())
        _insert_ticket(db, ticket_id=ticket_id, pin="654321")
        result = verify_and_check_in_ticket(
            ticket_id=ticket_id,
            vendor_id=SHOP_B,
            pin="654321",
        )
        assert result.to_status == "checked_in"
        assert _ticket_status(db, ticket_id) == "checked_in"


@pytest.mark.usefixtures("db", "db_url_env")
class TestTicketVerifyHttp:
    def test_verify_http_success(self, db: PgConn, monkeypatch: pytest.MonkeyPatch) -> None:
        ticket_id = str(uuid.uuid4())
        secret = "http-secret"
        _insert_ticket(db, ticket_id=ticket_id, qr_secret=secret)
        now = datetime.now(UTC)
        code = build_qr_code(
            ticket_id=ticket_id,
            ticket_secret=secret,
            window=current_window(now),
        )
        _mock_auth(monkeypatch, VENDOR_B_OWNER)
        monkeypatch.setattr(
            "app.routers.ticket_verify.bump_rate_counter",
            lambda **kwargs: (True, 0),
        )

        service_wrapper = MagicMock()
        real_client = MagicMock()
        real_client.table.side_effect = lambda name: _VendorLookupTable(name)
        service_wrapper.client = real_client

        app = create_app()
        app.dependency_overrides[get_supabase_client] = lambda: service_wrapper

        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.post(
                "/tickets/verify",
                headers={"Authorization": f"Bearer {TOKEN_B}"},
                json={
                    "ticket_id": ticket_id,
                    "event_id": FESTIVAL_EVENT,
                    "instance_id": FESTIVAL_INSTANCE,
                    "code": code,
                },
            )

        assert response.status_code == 200
        payload = response.json()
        assert payload["ticket_id"] == ticket_id
        assert payload["to_status"] == "checked_in"
        assert payload["event_id"] == FESTIVAL_EVENT
        assert payload["instance_id"] == FESTIVAL_INSTANCE
        assert payload["holder_name"] == "Chanda Mwansa"
        assert payload["ticket_type_name"]
        assert "qr_secret" not in payload
        assert "pin_hash" not in payload
        assert _ticket_status(db, ticket_id) == "checked_in"


def test_http_authz_mock_loads_organiser_and_allows_owner() -> None:
    """Postgres-free: HTTP verify now looks up events before vendors."""
    service_wrapper = MagicMock()
    real_client = MagicMock()
    real_client.table.side_effect = lambda name: _VendorLookupTable(name)
    service_wrapper.client = real_client

    context = _load_event_organiser(service_wrapper, FESTIVAL_EVENT)
    assert context["vendor_id"] == SHOP_B
    assert context["owner_user_id"] == VENDOR_B_OWNER
    assert context["event_id"] == FESTIVAL_EVENT

    vendor_id = _require_scanner_access(
        service_wrapper,
        user_id=VENDOR_B_OWNER,
        event_id=FESTIVAL_EVENT,
        allowed=SCAN_ROLES,
    )
    assert vendor_id == SHOP_B


class _VendorLookupTable:
    def __init__(self, name: str) -> None:
        self._name = name

    def select(self, columns: str) -> _VendorLookupQuery:
        return _VendorLookupQuery(self._name)


class _VendorLookupQuery:
    """Service-role mock for HTTP verify authz.

    `_load_event_organiser` reads `events` then `vendors`. Owner match in
    `load_event_role` short-circuits before `event_team_members`.
    """

    def __init__(self, name: str) -> None:
        self._name = name
        self._filters: dict[str, Any] = {}

    def eq(self, column: str, value: Any) -> _VendorLookupQuery:
        self._filters[column] = value
        return self

    def is_(self, column: str, value: Any) -> _VendorLookupQuery:
        self._filters[column] = value
        return self

    def maybe_single(self) -> _VendorLookupQuery:
        return self

    def execute(self) -> MagicMock:
        if self._name == "events":
            event_id = str(self._filters.get("id") or FESTIVAL_EVENT)
            return MagicMock(
                data={
                    "id": event_id,
                    "organiser_vendor_id": SHOP_B,
                    "title": "Festival",
                }
            )
        if self._name == "vendors":
            return MagicMock(
                data={
                    "id": SHOP_B,
                    "owner_user_id": VENDOR_B_OWNER,
                }
            )
        if self._name == "event_team_members":
            return MagicMock(data=None)
        raise AssertionError(f"unexpected table {self._name}")


def _insert_event_with_ticket_type(db: PgConn, *, status: str = "published") -> dict[str, str]:
    event_id = str(uuid.uuid4())
    instance_id = str(uuid.uuid4())
    ticket_type_id = str(uuid.uuid4())
    slug = f"verify-{event_id[:8]}"
    db.run(
        f"""
        INSERT INTO public.events (
          id, organiser_vendor_id, title, slug, venue, lat, lng, status
        ) VALUES (
          '{event_id}', '{SHOP_B}', 'Verify Event', '{slug}',
          'Lusaka Showgrounds', -15.4167, 28.2833, '{status}'
        );
        INSERT INTO public.event_instances (id, event_id, starts_at, capacity)
        VALUES ('{instance_id}', '{event_id}', now() + interval '30 days', 10);
        INSERT INTO public.ticket_types (
          id, event_id, kind, name, price_ngwee
        ) VALUES ('{ticket_type_id}', '{event_id}', 'fixed', 'GA', 20000);
        """
    )
    return {
        "event_id": event_id,
        "instance_id": instance_id,
        "ticket_type_id": ticket_type_id,
    }


class _ServiceWrapper:
    def __init__(self) -> None:
        class _Client:
            def table(self, name: str) -> Any:
                raise RuntimeError("use SQL fixtures in this module")

        self.client = _Client()


def test_verify_ticket_pin_accepts_sealed_storage() -> None:
    ticket_id = str(uuid.uuid4())
    stored = seal_pin_storage(pin="445566", ticket_id=ticket_id)
    assert verify_ticket_pin(pin="445566", ticket_id=ticket_id, pin_hash=stored)
    assert not verify_ticket_pin(pin="000000", ticket_id=ticket_id, pin_hash=stored)


@pytest.mark.usefixtures("db", "db_url_env")
class TestTicketVerifyEndToEnd:
    def test_qr_check_in_on_freshly_issued_ticket(self, db: PgConn) -> None:
        fixture = _insert_event_with_ticket_type(db)
        service = _ServiceWrapper()
        checkout = add_ticket_to_checkout(
            service,
            customer_id=CUSTOMER_A,
            instance_id=fixture["instance_id"],
            ticket_type_id=fixture["ticket_type_id"],
            qty=1,
        )
        payment_id = str(uuid.uuid4())
        db.run(
            f"""
            INSERT INTO public.payments (
              id, checkout_group_id, provider, rail, lenco_reference, amount_ngwee, status
            ) VALUES (
              '{payment_id}', '{checkout.checkout_group_id}', 'lenco', 'mtn',
              'pay-{payment_id[:8]}', 20000, 'success'
            );
            """
        )
        issue_tickets_for_paid_order(service, checkout.order_id)
        ticket_id = checkout.claimed_ticket_ids[0]
        row = db.run(f"SELECT qr_secret FROM public.tickets WHERE id = '{ticket_id}';")
        assert row.ok and row.rows and row.rows[0]
        secret = row.rows[0]
        now = datetime(2026, 7, 10, 12, 0, 0, tzinfo=UTC)
        code = build_qr_code(ticket_id=ticket_id, ticket_secret=secret, window=current_window(now))
        result = verify_and_check_in_ticket(
            ticket_id=ticket_id,
            vendor_id=SHOP_B,
            code=code,
            now=now,
        )
        assert result.to_status == "checked_in"

    def test_pin_check_in_on_freshly_issued_ticket(self, db: PgConn) -> None:
        fixture = _insert_event_with_ticket_type(db)
        service = _ServiceWrapper()
        checkout = add_ticket_to_checkout(
            service,
            customer_id=CUSTOMER_A,
            instance_id=fixture["instance_id"],
            ticket_type_id=fixture["ticket_type_id"],
            qty=1,
        )
        payment_id = str(uuid.uuid4())
        db.run(
            f"""
            INSERT INTO public.payments (
              id, checkout_group_id, provider, rail, lenco_reference, amount_ngwee, status
            ) VALUES (
              '{payment_id}', '{checkout.checkout_group_id}', 'lenco', 'mtn',
              'pay-{payment_id[:8]}', 20000, 'success'
            );
            """
        )
        issue_tickets_for_paid_order(service, checkout.order_id)
        ticket_id = checkout.claimed_ticket_ids[0]
        pin_row = db.run(f"SELECT pin_hash FROM public.tickets WHERE id = '{ticket_id}';")
        assert pin_row.ok and pin_row.rows
        pin_hash = pin_row.rows[0]
        pin = extract_pin_for_holder(pin_hash, ticket_id=ticket_id)
        assert pin is not None
        result = verify_and_check_in_ticket(
            ticket_id=ticket_id,
            vendor_id=SHOP_B,
            pin=pin,
        )
        assert result.to_status == "checked_in"

    def test_paid_order_issues_and_admits_after_event_unpublished(self, db: PgConn) -> None:
        """Payment confirmed after an admin unpublish: buyer still gets a valid ticket."""
        fixture = _insert_event_with_ticket_type(db)
        service = _ServiceWrapper()
        checkout = add_ticket_to_checkout(
            service,
            customer_id=CUSTOMER_A,
            instance_id=fixture["instance_id"],
            ticket_type_id=fixture["ticket_type_id"],
            qty=1,
        )
        payment_id = str(uuid.uuid4())
        assert db.run(
            f"""
            INSERT INTO public.payments (
              id, checkout_group_id, provider, rail, lenco_reference, amount_ngwee, status
            ) VALUES (
              '{payment_id}', '{checkout.checkout_group_id}', 'lenco', 'mtn',
              'pay-{payment_id[:8]}', 20000, 'success'
            );
            UPDATE public.events SET status = 'draft' WHERE id = '{fixture["event_id"]}';
            """
        ).ok
        issued = issue_tickets_for_paid_order(service, checkout.order_id)
        assert issued.issued_count == 1
        ticket_id = checkout.claimed_ticket_ids[0]
        # Existing credentials stay mutable (transfer re-key) while unpublished.
        assert db.run(
            f"UPDATE public.tickets SET holder_name = 'Mutale' WHERE id = '{ticket_id}';"
        ).ok
        row = db.run(f"SELECT qr_secret FROM public.tickets WHERE id = '{ticket_id}';")
        assert row.ok and row.rows and row.rows[0]
        now = datetime(2026, 7, 10, 12, 0, 0, tzinfo=UTC)
        code = build_qr_code(
            ticket_id=ticket_id, ticket_secret=row.rows[0], window=current_window(now)
        )
        result = verify_and_check_in_ticket(
            ticket_id=ticket_id, vendor_id=SHOP_B, code=code, now=now
        )
        assert result.to_status == "checked_in"

    def test_unpublished_event_takes_no_new_unpaid_claims(self, db: PgConn) -> None:
        fixture = _insert_event_with_ticket_type(db, status="draft")
        result = db.run(
            f"""
            INSERT INTO public.tickets (instance_id, ticket_type_id, holder_user_id, status)
            VALUES ('{fixture["instance_id"]}', '{fixture["ticket_type_id"]}',
                    '{CUSTOMER_A}', 'issued');
            """
        )
        assert not result.ok
        assert "published" in (result.error or "")

    def test_unpaid_hold_cannot_check_in(self, db: PgConn) -> None:
        fixture = _insert_event_with_ticket_type(db)
        service = _ServiceWrapper()
        checkout = add_ticket_to_checkout(
            service,
            customer_id=CUSTOMER_A,
            instance_id=fixture["instance_id"],
            ticket_type_id=fixture["ticket_type_id"],
            qty=1,
        )
        ticket_id = checkout.claimed_ticket_ids[0]
        with pytest.raises(AppError) as exc:
            verify_and_check_in_ticket(
                ticket_id=ticket_id,
                vendor_id=SHOP_B,
                pin="123456",
            )
        assert exc.value.code == "ticket_unpaid_hold"


@pytest.mark.usefixtures("db", "db_url_env")
class TestTicketVerifyManualPinFallback:
    """The organiser scanner's manual (PIN) fallback contract.

    The vendor event scanner's manual entry posts `{ticket_id, event_id,
    instance_id, pin}` to `POST /tickets/verify`. These assert the three
    verdicts that surface tell the truth — admitted, wrong PIN, already spent —
    and that none of them can be reached without event-scan authorization.
    """

    def test_incorrect_pin_is_rejected_and_leaves_the_ticket_issued(self, db: PgConn) -> None:
        ticket_id = str(uuid.uuid4())
        _insert_ticket(db, ticket_id=ticket_id, pin="654321")

        with pytest.raises(AppError) as exc:
            verify_and_check_in_ticket(
                ticket_id=ticket_id,
                vendor_id=SHOP_B,
                pin="000000",
                expected_event_id=FESTIVAL_EVENT,
                expected_instance_id=FESTIVAL_INSTANCE,
            )

        assert exc.value.code == "ticket_invalid_pin"
        assert exc.value.http_status == 422
        # A wrong PIN must never burn the ticket.
        assert _ticket_status(db, ticket_id) == "issued"
        assert not _ticket_checked_in(db, ticket_id)

    def test_second_pin_check_in_of_the_same_ticket_is_rejected(self, db: PgConn) -> None:
        ticket_id = str(uuid.uuid4())
        _insert_ticket(db, ticket_id=ticket_id, pin="654321")

        first = verify_and_check_in_ticket(
            ticket_id=ticket_id,
            vendor_id=SHOP_B,
            pin="654321",
            expected_event_id=FESTIVAL_EVENT,
            expected_instance_id=FESTIVAL_INSTANCE,
        )
        assert first.to_status == "checked_in"

        with pytest.raises(AppError) as exc:
            verify_and_check_in_ticket(
                ticket_id=ticket_id,
                vendor_id=SHOP_B,
                pin="654321",
                expected_event_id=FESTIVAL_EVENT,
                expected_instance_id=FESTIVAL_INSTANCE,
            )

        assert exc.value.code == "ticket_already_checked_in"
        assert exc.value.http_status == 409
        # Single-use: the original admission stands, unchanged.
        assert _ticket_status(db, ticket_id) == "checked_in"
        assert "pin_hash" not in exc.value.details
        assert "qr_secret" not in exc.value.details

    def test_http_manual_pin_payload_checks_in(
        self,
        db: PgConn,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Exactly the body the vendor manual fallback sends."""
        ticket_id = str(uuid.uuid4())
        _insert_ticket(db, ticket_id=ticket_id, pin="654321")
        _mock_auth(monkeypatch, VENDOR_B_OWNER)
        monkeypatch.setattr(
            "app.routers.ticket_verify.bump_rate_counter",
            lambda **kwargs: (True, 0),
        )

        service_wrapper = MagicMock()
        real_client = MagicMock()
        real_client.table.side_effect = lambda name: _VendorLookupTable(name)
        service_wrapper.client = real_client

        app = create_app()
        app.dependency_overrides[get_supabase_client] = lambda: service_wrapper

        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.post(
                "/tickets/verify",
                headers={"Authorization": f"Bearer {TOKEN_B}"},
                json={
                    "ticket_id": ticket_id,
                    "event_id": FESTIVAL_EVENT,
                    "instance_id": FESTIVAL_INSTANCE,
                    "pin": "654321",
                },
            )

        assert response.status_code == 200
        payload = response.json()
        assert payload["to_status"] == "checked_in"
        assert payload["event_id"] == FESTIVAL_EVENT
        assert payload["instance_id"] == FESTIVAL_INSTANCE
        # The response is a check-in receipt, never a credential echo.
        assert "pin" not in payload
        assert "pin_hash" not in payload
        assert "qr_secret" not in payload
        assert _ticket_status(db, ticket_id) == "checked_in"

    def test_http_manual_pin_denied_without_event_scan_role(
        self,
        db: PgConn,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A signed-in user outside SCAN_ROLES cannot check a ticket in by PIN."""
        ticket_id = str(uuid.uuid4())
        _insert_ticket(db, ticket_id=ticket_id, pin="654321")
        # Authenticated, but neither the organiser owner nor an event team member:
        # `_VendorLookupQuery` returns no `event_team_members` row for anyone.
        _mock_auth(monkeypatch, CUSTOMER_A)
        monkeypatch.setattr(
            "app.routers.ticket_verify.bump_rate_counter",
            lambda **kwargs: (True, 0),
        )

        service_wrapper = MagicMock()
        real_client = MagicMock()
        real_client.table.side_effect = lambda name: _VendorLookupTable(name)
        service_wrapper.client = real_client

        app = create_app()
        app.dependency_overrides[get_supabase_client] = lambda: service_wrapper

        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.post(
                "/tickets/verify",
                headers={"Authorization": "Bearer outsider-token"},
                json={
                    "ticket_id": ticket_id,
                    "event_id": FESTIVAL_EVENT,
                    "instance_id": FESTIVAL_INSTANCE,
                    "pin": "654321",
                },
            )

        assert response.status_code == 403
        # Refused before any state change: the ticket is still admissible.
        assert _ticket_status(db, ticket_id) == "issued"
        assert not _ticket_checked_in(db, ticket_id)
