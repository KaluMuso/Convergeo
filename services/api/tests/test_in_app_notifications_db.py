"""Disposable-Postgres contract tests for the in-app notification center migration.

Proves (against the real migration chain, not a fake client):

* outbox enqueues and the registry-silent domain transitions create in-app rows
  in the same transaction — incl. the vendor-driven ``order_status_changed``
  rows that previously reached the customer on no channel at all;
* params are allow-listed (no pickup PIN / notes copied from the outbox);
* admin rows fan out per admin user;
* RLS: a user reads and marks only their own rows; content columns are
  immutable; seen/read timestamps never clear.

Run with ``IN_APP_NOTIF_TEST_DATABASE_URL`` pointing at a disposable local
database whose name ends in ``_test`` (it is wiped and re-migrated), e.g.
``postgresql://postgres:postgres@127.0.0.1:5432/vergeo5_notif_test``.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from urllib.parse import urlsplit

import pytest
from tests.rls.conftest import (
    PgConn,
    apply_migrations,
    seed_matrix_fixtures,
)

DATABASE_URL = os.environ.get("IN_APP_NOTIF_TEST_DATABASE_URL", "")

CUSTOMER_A = "11111111-1111-1111-1111-111111111111"
CUSTOMER_B = "22222222-2222-2222-2222-222222222222"
VENDOR_A_OWNER = "33333333-3333-3333-3333-333333333333"
ADMIN = "66666666-6666-6666-6666-666666666666"
VENDOR_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
ORDER_PENDING = "c2000000-0000-0000-0000-000000000002"
ORDER_PAID = "c2000000-0000-0000-0000-000000000001"
INSTANCE = "e1000000-0000-0000-0000-000000000001"
TICKET_TYPE = "e2000000-0000-0000-0000-000000000001"

SEEDED_A = "aa000000-0000-4000-8000-00000000000a"
SEEDED_B = "bb000000-0000-4000-8000-00000000000b"


@pytest.fixture(scope="module")
def db() -> Iterator[PgConn]:
    if not DATABASE_URL:
        pytest.skip("Set IN_APP_NOTIF_TEST_DATABASE_URL to a disposable *_test database")
    parsed = urlsplit(DATABASE_URL)
    if parsed.hostname not in {"127.0.0.1", "localhost"} or not parsed.path.endswith("_test"):
        pytest.fail("In-app notification DB test requires a local disposable *_test database")
    # Fresh database every run: the migration chain owns several schemas, so a
    # public-only reset would replay into leftovers.
    dbname = parsed.path.lstrip("/")
    admin = PgConn(DATABASE_URL.replace(parsed.path, "/postgres", 1))
    for statement in (
        f"DROP DATABASE IF EXISTS {dbname} WITH (FORCE)",
        f"CREATE DATABASE {dbname}",
    ):
        recreated = admin.run(statement)
        assert recreated.ok, recreated.error
    conn = PgConn(DATABASE_URL)
    apply_migrations(conn)
    seed_matrix_fixtures(conn)
    seeded = conn.run(
        f"""
        INSERT INTO public.in_app_notifications
          (id, recipient_user_id, audience, type, i18n_key, params, link_path, dedupe_key)
        VALUES
          ('{SEEDED_A}', '{CUSTOMER_A}', 'customer', 'order_shipped',
           'notifications.inApp.customer.order_shipped', '{{"ref":"AAAA0000"}}',
           '/account/orders/x', 'seed:a'),
          ('{SEEDED_B}', '{CUSTOMER_B}', 'customer', 'order_shipped',
           'notifications.inApp.customer.order_shipped', '{{"ref":"BBBB0000"}}',
           '/account/orders/y', 'seed:b');
        INSERT INTO public.web_push_subscriptions (user_id, audience, endpoint, p256dh, auth_secret)
        VALUES ('{CUSTOMER_A}', 'customer', 'https://push.example.test/a',
                'p256dh-key-material-aaaa', 'auth-aaaa');
        """
    )
    assert seeded.ok, seeded.error
    yield conn


def _tx(db: PgConn, body: str) -> list[str]:
    """Run ``body`` in a rolled-back transaction as postgres; return output rows."""
    result = db.run_script(f"BEGIN;\n{body}\nROLLBACK;\n")
    assert result.ok, result.error
    return [row for row in result.rows if row not in {"BEGIN", "ROLLBACK", "INSERT 0 1"}]


def _outbox(dedupe: str, template: str, payload: str) -> str:
    return (
        "INSERT INTO public.notification_outbox (dedupe_key, channel, template, payload) "
        f"VALUES ('{dedupe}', 'whatsapp', '{template}', '{payload}'::jsonb);"
    )


def test_vendor_status_change_notifies_customer_in_app(db: PgConn) -> None:
    rows = _tx(
        db,
        _outbox(
            f"order-status-changed:{ORDER_PAID}:shipped:whatsapp",
            "order_status_changed",
            f'{{"order_id":"{ORDER_PAID}","customer_id":"{CUSTOMER_A}",'
            '"from_status":"confirmed","to_status":"shipped","note":"Courier 0977 123456"}',
        )
        + f"""
        SELECT recipient_user_id || '|' || audience || '|' || type || '|' || i18n_key
               || '|' || link_path || '|' || params::text
        FROM public.in_app_notifications WHERE dedupe_key = 'order_shipped:{ORDER_PAID}';
        """,
    )
    assert rows == [
        f"{CUSTOMER_A}|customer|order_shipped|notifications.inApp.customer.order_shipped"
        f'|/account/orders/{ORDER_PAID}|{{"ref": "C2000000"}}'
    ]


@pytest.mark.parametrize(
    ("to_status", "expected_type"),
    [
        ("confirmed", "order_confirmed"),
        ("cancelled", "order_rejected"),
        ("processing", "order_packed"),
    ],
)
def test_each_vendor_transition_maps_to_customer_type(
    db: PgConn, to_status: str, expected_type: str
) -> None:
    rows = _tx(
        db,
        _outbox(
            f"order-status-changed:{ORDER_PAID}:{to_status}:whatsapp",
            "order_status_changed",
            f'{{"order_id":"{ORDER_PAID}","to_status":"{to_status}"}}',
        )
        + f"SELECT string_agg(type || '/' || audience, ',') FROM public.in_app_notifications "
        f"WHERE dedupe_key LIKE '%:{ORDER_PAID}';",
    )
    assert rows == [f"{expected_type}/customer"]


def _ready(order_id: str) -> str:
    return _outbox(
        f"order-status-changed:{order_id}:ready:whatsapp",
        "order_status_changed",
        f'{{"order_id":"{order_id}","to_status":"ready"}}',
    )


def _fulfil(order_id: str, fulfilment: str) -> str:
    # Wrapped so psql prints no "UPDATE 1" line among the rows the test reads.
    return (
        f"WITH changed AS (UPDATE public.orders SET fulfilment = '{fulfilment}' "
        f"WHERE id = '{order_id}' RETURNING 1) SELECT 1 FROM changed WHERE false;"
    )


@pytest.mark.parametrize(
    ("fulfilment", "expected_type"),
    [("pickup", "order_ready_pickup"), ("delivery", "order_ready_delivery")],
)
def test_ready_wording_follows_how_the_order_reaches_the_buyer(
    db: PgConn, fulfilment: str, expected_type: str
) -> None:
    rows = _tx(
        db,
        _fulfil(ORDER_PAID, fulfilment)
        + _ready(ORDER_PAID)
        + "SELECT string_agg(type || '|' || i18n_key || '|' || audience || '|' || link_path, ',') "
        f"FROM public.in_app_notifications WHERE dedupe_key LIKE '%:{ORDER_PAID}';",
    )
    assert rows == [
        f"{expected_type}|notifications.inApp.customer.{expected_type}"
        f"|customer|/account/orders/{ORDER_PAID}"
    ]


def test_mixed_pickup_and_delivery_orders_each_get_their_own_wording(db: PgConn) -> None:
    rows = _tx(
        db,
        _fulfil(ORDER_PAID, "delivery")
        + _fulfil(ORDER_PENDING, "pickup")
        + _ready(ORDER_PAID)
        + _ready(ORDER_PENDING)
        + "SELECT string_agg(dedupe_key, ',' ORDER BY dedupe_key) "
        "FROM public.in_app_notifications WHERE dedupe_key LIKE 'order_ready%';",
    )
    assert rows == [f"order_ready_delivery:{ORDER_PAID},order_ready_pickup:{ORDER_PENDING}"]


def test_order_placed_notifies_vendor_and_customer(db: PgConn) -> None:
    rows = _tx(
        db,
        _outbox(
            f"order_placed:{ORDER_PENDING}:whatsapp",
            "vendor_new_order",
            f'{{"order_id":"{ORDER_PENDING}","recipient_id":"{VENDOR_A_OWNER}"}}',
        )
        + f"""
        SELECT string_agg(audience || ':' || recipient_user_id || ':' || link_path, ','
                          ORDER BY audience)
        FROM public.in_app_notifications WHERE dedupe_key = 'order_placed:{ORDER_PENDING}';
        """,
    )
    assert rows == [
        f"customer:{CUSTOMER_A}:/account/orders/{ORDER_PENDING},"
        f"vendor:{VENDOR_A_OWNER}:/orders/{ORDER_PENDING}"
    ]


def test_twin_lifecycle_rows_dedupe_and_pickup_secrets_are_not_copied(db: PgConn) -> None:
    rows = _tx(
        db,
        _fulfil(ORDER_PAID, "pickup")
        + _ready(ORDER_PAID)
        + _outbox(
            f"order_ready_pickup:{ORDER_PAID}:whatsapp",
            "order_ready_pickup",
            f'{{"order_id":"{ORDER_PAID}","recipient_id":"{CUSTOMER_A}",'
            '"pickup_pin":"482913","pickup_qr_token":"qr-secret","pickup_details":"PIN 482913"}',
        )
        + f"""
        SELECT count(*) || '|' || bool_or(params::text LIKE '%482913%')::text
        FROM public.in_app_notifications WHERE dedupe_key = 'order_ready_pickup:{ORDER_PAID}';
        """,
    )
    assert rows == ["1|false"]


def test_unknown_order_and_unmapped_template_are_noops(db: PgConn) -> None:
    rows = _tx(
        db,
        _outbox(
            "order-status-changed:x:shipped:whatsapp",
            "order_status_changed",
            '{"order_id":"not-a-uuid","to_status":"shipped"}',
        )
        + _outbox("beta:x:whatsapp", "beta_feedback", "{}")
        + "SELECT count(*) FROM public.in_app_notifications WHERE dedupe_key NOT LIKE 'seed:%';",
    )
    assert rows == ["0"]


def test_kyc_submitted_notifies_vendor_and_fans_out_to_admins(db: PgConn) -> None:
    rows = _tx(
        db,
        f"""
        INSERT INTO public.kyc_records (vendor_id, tier, status)
        VALUES ('{VENDOR_A}', 1, 'submitted');
        SELECT string_agg(audience || ':' || recipient_user_id, ',' ORDER BY audience)
        FROM public.in_app_notifications WHERE type = 'kyc_submitted';
        """,
    )
    assert rows == [f"admin:{ADMIN},vendor:{VENDOR_A_OWNER}"]


def test_kyc_decision_from_outbox_reaches_vendor_owner(db: PgConn) -> None:
    rows = _tx(
        db,
        _outbox(
            "kyc-approved:k1:whatsapp",
            "kyc_approved",
            f'{{"vendor_id":"{VENDOR_A}","owner_user_id":"{VENDOR_A_OWNER}"}}',
        )
        + "SELECT recipient_user_id || '|' || audience FROM public.in_app_notifications "
        "WHERE type = 'kyc_approved';",
    )
    assert rows == [f"{VENDOR_A_OWNER}|vendor"]


# Distinct accounts per admin-panel role shape; created inside each rolled-back
# transaction so the shared fixtures stay untouched.
SUPERADMIN = "77000000-0000-4000-8000-000000000001"
MODERATOR = "77000000-0000-4000-8000-000000000002"
RBAC_FINANCE = "77000000-0000-4000-8000-000000000003"
RBAC_VENDORS = "77000000-0000-4000-8000-000000000004"
RBAC_ANALYTICS = "77000000-0000-4000-8000-000000000005"

_ADMIN_FANOUT_SETUP = f"""
INSERT INTO auth.users (id, email, created_at) VALUES
  ('{SUPERADMIN}', 'sa@example.test', now()),
  ('{MODERATOR}', 'mod@example.test', now()),
  ('{RBAC_FINANCE}', 'fin@example.test', now()),
  ('{RBAC_VENDORS}', 'ven@example.test', now()),
  ('{RBAC_ANALYTICS}', 'ana@example.test', now());
INSERT INTO public.admin_roles (key, name, permissions) VALUES
  ('rbac_finance', 'Finance', ARRAY['finance.read']),
  ('rbac_vendors', 'Vendor reviewers', ARRAY['vendors.manage']),
  ('rbac_analytics', 'Analytics', ARRAY['analytics.read']);
INSERT INTO public.user_roles (user_id, role) VALUES
  ('{SUPERADMIN}', 'superadmin'),
  ('{MODERATOR}', 'moderator'),
  ('{RBAC_FINANCE}', 'rbac_finance'),
  ('{RBAC_VENDORS}', 'rbac_vendors'),
  ('{RBAC_ANALYTICS}', 'rbac_analytics');
"""


def _admin_recipients(db: PgConn, action_sql: str, notification_type: str) -> str:
    rows = _tx(
        db,
        _ADMIN_FANOUT_SETUP
        + action_sql
        + f"""
        SELECT string_agg(recipient_user_id::text, ',' ORDER BY recipient_user_id)
        FROM public.in_app_notifications
        WHERE type = '{notification_type}' AND audience = 'admin';
        """,
    )
    return rows[-1]


def test_kyc_submitted_fans_out_to_every_kyc_capable_admin_role(db: PgConn) -> None:
    got = _admin_recipients(
        db,
        f"INSERT INTO public.kyc_records (vendor_id, tier, status) "
        f"VALUES ('{VENDOR_A}', 1, 'submitted');",
        "kyc_submitted",
    )
    # admin + superadmin + moderator + vendors.manage rbac; NOT finance/analytics-only.
    assert set(got.split(",")) == {ADMIN, SUPERADMIN, MODERATOR, RBAC_VENDORS}


def test_dispute_opened_fans_out_to_every_dispute_capable_admin_role(db: PgConn) -> None:
    got = _admin_recipients(
        db,
        f"INSERT INTO public.disputes (order_id, opener_user_id) "
        f"VALUES ('{ORDER_PAID}', '{CUSTOMER_A}');",
        "dispute_opened",
    )
    # admin + superadmin + finance.read rbac; moderator has no finance.read.
    assert set(got.split(",")) == {ADMIN, SUPERADMIN, RBAC_FINANCE}


def test_admin_fanout_is_deduped_for_multi_role_users(db: PgConn) -> None:
    rows = _tx(
        db,
        _ADMIN_FANOUT_SETUP
        + f"""
        INSERT INTO public.user_roles (user_id, role) VALUES ('{SUPERADMIN}', 'admin');
        INSERT INTO public.disputes (order_id, opener_user_id)
        VALUES ('{ORDER_PAID}', '{CUSTOMER_A}');
        SELECT count(*) FROM public.in_app_notifications
        WHERE type = 'dispute_opened' AND audience = 'admin'
          AND recipient_user_id = '{SUPERADMIN}';
        """,
    )
    assert rows[-1] == "1"


def test_dispute_opened_notifies_admins_and_vendor(db: PgConn) -> None:
    rows = _tx(
        db,
        f"""
        INSERT INTO public.disputes (order_id, opener_user_id)
        VALUES ('{ORDER_PAID}', '{CUSTOMER_A}');
        SELECT string_agg(audience || ':' || recipient_user_id, ',' ORDER BY audience)
        FROM public.in_app_notifications WHERE type = 'dispute_opened';
        """,
    )
    assert rows == [f"admin:{ADMIN},vendor:{VENDOR_A_OWNER}"]


def test_ticket_issued_notifies_holder(db: PgConn) -> None:
    rows = _tx(
        db,
        f"""
        INSERT INTO public.tickets (instance_id, ticket_type_id, holder_user_id, status)
        VALUES ('{INSTANCE}', '{TICKET_TYPE}', '{CUSTOMER_B}', 'issued');
        SELECT recipient_user_id || '|' || link_path FROM public.in_app_notifications
        WHERE type = 'ticket_issued';
        """,
    )
    assert rows == [f"{CUSTOMER_B}|/account/tickets"]


# --- RLS -----------------------------------------------------------------------


def _as(db: PgConn, user_id: str, sql: str) -> tuple[bool, list[str], str | None]:
    result = db.run_as("authenticated", sql, user_id=user_id)
    return result.ok, result.rows, result.error


def test_user_reads_only_own_rows(db: PgConn) -> None:
    ok, rows, error = _as(
        db, CUSTOMER_A, "SELECT string_agg(id::text, ',') FROM public.in_app_notifications;"
    )
    assert ok, error
    assert rows == [SEEDED_A]
    ok, rows, error = _as(
        db,
        CUSTOMER_B,
        f"SELECT count(*) FROM public.in_app_notifications WHERE id = '{SEEDED_A}';",
    )
    assert ok, error
    assert rows == ["0"]


def test_anon_cannot_read(db: PgConn) -> None:
    result = db.run_as("anon", "SELECT count(*) FROM public.in_app_notifications;")
    assert not result.ok
    assert "permission denied" in (result.error or "").lower()


def test_user_marks_only_own_rows_seen(db: PgConn) -> None:
    ok, rows, error = _as(
        db,
        CUSTOMER_B,
        "WITH u AS (UPDATE public.in_app_notifications SET seen_at = now() "
        f"WHERE id = '{SEEDED_A}' RETURNING 1) SELECT count(*) FROM u;",
    )
    assert ok, error
    assert rows == ["0"]
    ok, rows, error = _as(
        db,
        CUSTOMER_A,
        "WITH u AS (UPDATE public.in_app_notifications SET read_at = now() "
        f"WHERE id = '{SEEDED_A}' RETURNING seen_at IS NOT NULL) SELECT * FROM u;",
    )
    assert ok, error
    assert rows == ["t"]


def test_content_columns_are_not_client_writable(db: PgConn) -> None:
    ok, _rows, error = _as(
        db,
        CUSTOMER_A,
        f"UPDATE public.in_app_notifications SET link_path = '/evil' WHERE id = '{SEEDED_A}';",
    )
    assert not ok
    assert "permission denied" in (error or "").lower()
    ok, _rows, error = _as(
        db,
        CUSTOMER_A,
        "INSERT INTO public.in_app_notifications (recipient_user_id, audience, type, i18n_key, "
        f"dedupe_key) VALUES ('{CUSTOMER_A}', 'customer', 'x_y', "
        "'notifications.inApp.customer.x_y', 'k');",
    )
    assert not ok
    assert "permission denied" in (error or "").lower()


def test_seen_timestamp_never_clears(db: PgConn) -> None:
    rows = _tx(
        db,
        f"""
        UPDATE public.in_app_notifications SET seen_at = now() WHERE id = '{SEEDED_A}';
        UPDATE public.in_app_notifications SET seen_at = NULL WHERE id = '{SEEDED_A}';
        SELECT (seen_at IS NOT NULL)::text FROM public.in_app_notifications WHERE id = '{SEEDED_A}';
        """,
    )
    assert rows[-1] == "true"


def test_push_subscriptions_are_owner_only(db: PgConn) -> None:
    ok, rows, error = _as(db, CUSTOMER_B, "SELECT count(*) FROM public.web_push_subscriptions;")
    assert ok, error
    assert rows == ["0"]
    ok, rows, error = _as(db, CUSTOMER_A, "SELECT count(*) FROM public.web_push_subscriptions;")
    assert ok, error
    assert rows == ["1"]


def test_web_push_flag_defaults_off(db: PgConn) -> None:
    result = db.run("SELECT enabled::text FROM public.feature_flags WHERE flag = 'web_push';")
    assert result.ok, result.error
    assert result.rows == ["false"]


def test_never_silent_templates_write_in_app_rows(db: PgConn) -> None:
    """E1/E4: cancelled/completed/payment_failed/payout/dispute_resolved/quote_accepted."""
    rows = _tx(
        db,
        _outbox(
            f"order_cancelled:{ORDER_PENDING}:whatsapp",
            "order_cancelled",
            f'{{"order_id":"{ORDER_PENDING}","recipient_id":"{CUSTOMER_A}"}}',
        )
        + _outbox(
            f"order_completed:{ORDER_PENDING}:whatsapp",
            "order_completed",
            f'{{"order_id":"{ORDER_PENDING}","recipient_id":"{CUSTOMER_A}"}}',
        )
        + _outbox(
            "payment_failed:group-1:whatsapp",
            "payment_failed",
            f'{{"recipient_id":"{CUSTOMER_A}","amount_ngwee":5000}}',
        )
        + _outbox(
            "payout_sent:po-1:whatsapp",
            "payout_sent",
            f'{{"recipient_id":"{VENDOR_A_OWNER}","amount_ngwee":290000}}',
        )
        + _outbox(
            "payout_failed:po-2:whatsapp",
            "payout_failed",
            f'{{"recipient_id":"{VENDOR_A_OWNER}"}}',
        )
        + _outbox(
            f"dispute_resolved:{ORDER_PENDING}:whatsapp",
            "dispute_resolved",
            f'{{"order_id":"{ORDER_PENDING}","recipient_id":"{CUSTOMER_A}"}}',
        )
        + _outbox(
            "service_quote_accepted:q-1:whatsapp",
            "service_quote_accepted",
            f'{{"recipient_id":"{VENDOR_A_OWNER}"}}',
        )
        + """
        SELECT string_agg(audience || ':' || type, ',' ORDER BY audience, type)
        FROM public.in_app_notifications
        WHERE dedupe_key NOT LIKE 'seed:%';
        """,
    )
    assert rows == [
        "customer:dispute_resolved,customer:order_cancelled,customer:order_completed,"
        "customer:payment_failed,vendor:payout_failed,vendor:payout_sent,vendor:quote_accepted"
    ]


def test_dispute_opened_and_ticket_issued_outbox_rows_do_not_duplicate_triggers(
    db: PgConn,
) -> None:
    rows = _tx(
        db,
        _outbox(
            "dispute_opened:d-1:whatsapp",
            "dispute_opened",
            f'{{"order_id":"{ORDER_PENDING}","recipient_id":"{VENDOR_A_OWNER}"}}',
        )
        + _outbox(
            "ticket_issued:t-1:whatsapp",
            "ticket_issued",
            f'{{"recipient_id":"{CUSTOMER_A}"}}',
        )
        + "SELECT count(*) FROM public.in_app_notifications WHERE dedupe_key LIKE '%:d-1%' "
        "OR dedupe_key LIKE '%:t-1%';",
    )
    assert rows == ["0"]
