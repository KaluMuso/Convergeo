"""DB-backed proof for the pickup-PIN lockout and the outbox scrub migration.

* ``_reserve_pin_attempt`` runs the real SQL (advisory lock + window count + insert)
  against the migrated database: 5 attempts reserve, the 6th reports seconds locked
  without inserting, orders are independent, and attempts older than the window do
  not count.
* The B7 scrub migration removes plaintext PINs / QR tokens from the outbox.
"""

from __future__ import annotations

import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from app.services.pickup import verify as v
from tests.rls.conftest import PgConn

VENDOR = "33333333-3333-3333-3333-333333333333"
_REPO_ROOT = Path(__file__).resolve().parents[4]
SCRUB = _REPO_ROOT / "supabase/migrations/20261129110000_scrub_pickup_pin_outbox.sql"
SCRUB_CONVERGEO_PLACEHOLDER = (
    _REPO_ROOT / "supabase/migrations/20261210120000_pickup_scrub_placeholder_convergeo.sql"
)


@pytest.fixture()
def app_db(db: PgConn, monkeypatch: pytest.MonkeyPatch) -> PgConn:
    monkeypatch.setenv("SUPABASE_DB_URL", db.dsn)
    return db


def _attempts(db: PgConn, order_id: str) -> int:
    res = db.run(
        "select count(*) from public.audit_log "
        f"where entity_type='order' and entity_id='{order_id}' "
        "and action='pickup_pin_attempt'"
    )
    assert res.ok, res.error
    return int(res.rows[-1])


def test_first_five_attempts_reserve_and_sixth_is_locked(app_db: PgConn) -> None:
    order = str(uuid.uuid4())
    assert [v._reserve_pin_attempt(order, VENDOR) for _ in range(5)] == [0] * 5
    locked = v._reserve_pin_attempt(order, VENDOR)
    assert 1 <= locked <= v.PIN_LOCK_WINDOW_MINUTES * 60
    assert _attempts(app_db, order) == 5  # the locked call recorded nothing


def test_lock_is_per_order(app_db: PgConn) -> None:
    a, b = str(uuid.uuid4()), str(uuid.uuid4())
    for _ in range(5):
        v._reserve_pin_attempt(a, VENDOR)
    assert v._reserve_pin_attempt(a, VENDOR) > 0
    assert v._reserve_pin_attempt(b, VENDOR) == 0


def test_attempts_outside_the_window_do_not_count(app_db: PgConn) -> None:
    order = str(uuid.uuid4())
    res = app_db.run(
        "insert into public.audit_log (actor, action, entity_type, entity_id, outcome, reason, at) "
        "select '" + VENDOR + "', 'pickup_pin_attempt', 'order', '" + order + "', 'success', "
        "'old', now() - interval '16 minutes' from generate_series(1, 5)"
    )
    assert res.ok, res.error
    assert v._reserve_pin_attempt(order, VENDOR) == 0


def test_scrub_removes_plaintext_pin_and_qr_token(app_db: PgConn) -> None:
    sent, odd = str(uuid.uuid4()), str(uuid.uuid4())
    payload = json.dumps(
        {
            "order_id": str(uuid.uuid4()),
            "pickup_pin": "123456",
            "pickup_qr_token": "token-not-a-real-secret",
            "pickup_details": "PIN 123456",
        }
    ).replace("'", "''")
    seed = app_db.run(
        "insert into public.notification_outbox (dedupe_key, channel, template, payload, status) "
        f"values ('scrub-{sent}', 'sms', 't', '{payload}', 'sent'), "
        f"('scrub-{odd}', 'sms', 't', '{{\"pickup_details\": \"Collect at the shop\"}}', 'sent')"
    )
    assert seed.ok, seed.error
    ran = app_db.run_file(SCRUB)
    assert ran.ok, ran.error
    rebranded = app_db.run_file(SCRUB_CONVERGEO_PLACEHOLDER)
    assert rebranded.ok, rebranded.error
    res = app_db.run(
        "select payload::text from public.notification_outbox "
        f"where dedupe_key = 'scrub-{sent}'"
    )
    assert res.ok, res.error
    scrubbed = json.loads(res.rows[-1])
    assert "pickup_pin" not in scrubbed and "pickup_qr_token" not in scrubbed
    assert "123456" not in res.rows[-1]
    assert scrubbed["pickup_details"] == "Your pickup PIN is in your Convergeo order page."
    untouched = app_db.run(
        "select payload ->> 'pickup_details' from public.notification_outbox "
        f"where dedupe_key = 'scrub-{odd}'"
    )
    assert untouched.rows[-1] == "Collect at the shop"
    # idempotent: a second run changes nothing
    assert app_db.run_file(SCRUB).ok


def test_concurrent_attempts_are_serialised_by_the_lock(app_db: PgConn) -> None:
    """12 simultaneous guesses on one order: exactly 5 reserve, 7 are locked.

    Without the advisory lock every thread would read the same stale count and
    all 12 would reserve.
    """
    order = str(uuid.uuid4())
    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(lambda _i: v._reserve_pin_attempt(order, VENDOR), range(12)))
    assert sorted(r == 0 for r in results).count(True) == v.PIN_LOCK_MAX_FAILURES
    assert _attempts(app_db, order) == v.PIN_LOCK_MAX_FAILURES
