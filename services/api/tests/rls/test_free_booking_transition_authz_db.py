"""A stranger cannot cancel, accept or decline someone else's free booking.

``transition_service_free_booking`` is the only ownership barrier for
``POST /me/free-bookings/{id}/cancel`` and the vendor accept/decline routes: the API
passes the caller as ``p_actor`` and the API runs on the service role (no RLS). This
exercises the real function on a migrated Postgres.
"""

from __future__ import annotations

import uuid
from collections.abc import Generator

import pytest
from tests.rls.conftest import (
    PERSONA_UIDS,
    Persona,
    PgConn,
    apply_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)

CUSTOMER = str(PERSONA_UIDS[Persona.CUSTOMER])
STRANGER = str(PERSONA_UIDS[Persona.OTHER_CUSTOMER])
OTHER_VENDOR_OWNER = str(PERSONA_UIDS[Persona.OTHER_VENDOR])


@pytest.fixture(scope="module")
def db() -> Generator[PgConn, None, None]:
    try:
        url = resolve_db_url()
        conn = PgConn(url)
        ping = conn.run("SELECT 1")
    except FileNotFoundError:
        pytest.skip("psql not available")
    if not ping.ok:
        pytest.skip(f"Postgres not reachable at {url}")
    if not schema_ready(conn):
        conn.run("DROP SCHEMA IF EXISTS public CASCADE")
        conn.run("CREATE SCHEMA public")
        conn.run("DROP SCHEMA IF EXISTS auth CASCADE")
        try:
            apply_migrations(conn)
        except Exception as exc:  # noqa: BLE001
            pytest.skip(f"migrations unavailable: {exc}")
    seed_matrix_fixtures(conn)
    yield conn


def _new_booking(db: PgConn) -> tuple[str, str]:
    """Insert a 'requested' booking for CUSTOMER on a seeded service; returns (id, vendor owner)."""
    booking_id = str(uuid.uuid4())
    seeded = db.run(
        """
        SELECT s.id::text || '|' || s.vendor_id::text || '|' || v.owner_user_id::text
        FROM public.services s JOIN public.vendors v ON v.id = s.vendor_id
        ORDER BY s.id LIMIT 1;
        """
    )
    assert seeded.ok and seeded.rows, seeded.error
    service_id, vendor_id, vendor_owner = seeded.rows[0].split("|")
    # One open request per customer per service is enforced; clear any earlier run.
    db.run(
        f"DELETE FROM public.service_free_bookings WHERE customer_id = '{CUSTOMER}'::uuid "
        f"AND service_id = '{service_id}'::uuid;"
    )
    inserted = db.run(
        f"""
        INSERT INTO public.service_free_bookings
          (id, service_id, vendor_id, customer_id, idempotency_key)
        VALUES ('{booking_id}'::uuid, '{service_id}'::uuid, '{vendor_id}'::uuid,
                '{CUSTOMER}'::uuid, 'authz-{booking_id[:12]}');
        """
    )
    assert inserted.ok, inserted.error
    return booking_id, vendor_owner


def _status(db: PgConn, booking_id: str) -> str:
    row = db.run(
        f"SELECT status FROM public.service_free_bookings WHERE id = '{booking_id}'::uuid;"
    )
    assert row.ok and row.rows, row.error
    return row.rows[0]


def _transition(db: PgConn, booking_id: str, to: str, actor: str):  # type: ignore[no-untyped-def]
    return db.run(
        f"SELECT public.transition_service_free_booking("
        f"'{booking_id}'::uuid, '{to}', '{actor}'::uuid);"
    )


def test_stranger_cannot_cancel_someone_elses_booking(db: PgConn) -> None:
    booking_id, _ = _new_booking(db)
    result = _transition(db, booking_id, "cancelled", STRANGER)
    assert not result.ok
    assert "only the customer may cancel" in (result.error or "")
    assert _status(db, booking_id) == "requested"


@pytest.mark.parametrize("to", ["accepted", "declined"])
def test_non_vendor_cannot_respond(db: PgConn, to: str) -> None:
    booking_id, vendor_owner = _new_booking(db)
    for actor in {STRANGER, CUSTOMER, OTHER_VENDOR_OWNER} - {vendor_owner}:
        result = _transition(db, booking_id, to, actor)
        assert not result.ok, f"{actor} must not be able to {to} this booking"
        assert "only the vendor may respond" in (result.error or "")
    assert _status(db, booking_id) == "requested"


def test_owner_controls_cancel_and_vendor_accept(db: PgConn) -> None:
    """Guards against the refusals above passing because the function always errors."""
    booking_id, vendor_owner = _new_booking(db)
    accepted = _transition(db, booking_id, "accepted", vendor_owner)
    assert accepted.ok, accepted.error
    assert _status(db, booking_id) == "accepted"
    cancelled = _transition(db, booking_id, "cancelled", CUSTOMER)
    assert cancelled.ok, cancelled.error
    assert _status(db, booking_id) == "cancelled"
