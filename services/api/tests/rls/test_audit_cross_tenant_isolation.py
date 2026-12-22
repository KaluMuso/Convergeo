"""Audit wave: row-level cross-tenant denials not covered by grant-level matrix probes.

The parametrized matrix in ``test_matrix.py`` proves GRANT + policy shape with DEFAULT
VALUES / WHERE false probes. These tests seed real fixture rows and assert peer personas
see zero rows (or get permission denied on writes) for customer-, vendor- and
admin-scoped tables that the headline cross-tenant block does not yet name.
"""

from __future__ import annotations

import uuid
from typing import Any

from tests.rls.conftest import PgConn, RoleSession
from tests.rls.test_matrix import _is_permission_denied

MODERATOR_ONLY = "d1000000-0000-0000-0000-0000000000d1"
DISPUTE_PROBE = "d2000000-0000-0000-0000-000000000001"
RETURN_PROBE = "d3000000-0000-0000-0000-000000000001"
NOTIFICATION_PROBE = "d4000000-0000-0000-0000-000000000001"
WPS_PROBE = "d5000000-0000-0000-0000-000000000001"


def _count(session: RoleSession, sql: str) -> int:
    result = session.execute(sql)
    assert result.ok, result.error
    return int(result.rows[0])


def test_cross_customer_cannot_read_checkout_group(
    as_other_customer: RoleSession, fixture_ids: dict[str, Any]
) -> None:
    group_id = fixture_ids["checkout_groups"]["paid"]
    assert (
        _count(
            as_other_customer,
            f"SELECT count(*)::int FROM public.checkout_groups WHERE id = '{group_id}'",
        )
        == 0
    )


def test_cross_customer_cannot_mutate_checkout_group(
    as_other_customer: RoleSession, fixture_ids: dict[str, Any], db: PgConn
) -> None:
    group_id = fixture_ids["checkout_groups"]["paid"]
    before = db.run(f"SELECT total_ngwee::text FROM public.checkout_groups WHERE id = '{group_id}'")
    assert before.ok and before.rows
    result = as_other_customer.execute(
        f"UPDATE public.checkout_groups SET total_ngwee = 1 WHERE id = '{group_id}'"
    )
    assert result.ok, "RLS-filtered UPDATE should succeed as no-op"
    after = db.run(f"SELECT total_ngwee::text FROM public.checkout_groups WHERE id = '{group_id}'")
    assert after.rows == before.rows


def test_cross_customer_cannot_read_order_item(
    as_other_customer: RoleSession, fixture_ids: dict[str, Any]
) -> None:
    item_id = fixture_ids["order_items"]["paid"]
    assert (
        _count(
            as_other_customer,
            f"SELECT count(*)::int FROM public.order_items WHERE id = '{item_id}'",
        )
        == 0
    )


def test_cross_vendor_cannot_read_peer_customer_order_item(
    as_other_vendor: RoleSession, fixture_ids: dict[str, Any]
) -> None:
    """Shop B must not see line items for shop A's sale to customer A."""
    item_id = fixture_ids["order_items"]["paid"]
    assert (
        _count(
            as_other_vendor,
            f"SELECT count(*)::int FROM public.order_items WHERE id = '{item_id}'",
        )
        == 0
    )


def test_cross_customer_cannot_read_peer_profile_pii(
    as_other_customer: RoleSession, fixture_ids: dict[str, Any]
) -> None:
    customer_a = fixture_ids["users"]["customer_a"]
    assert (
        _count(
            as_other_customer,
            f"SELECT count(*)::int FROM public.profiles WHERE id = '{customer_a}'",
        )
        == 0
    )


def test_moderator_without_admin_cannot_read_foreign_order(
    db: PgConn, fixture_ids: dict[str, Any]
) -> None:
    """Moderator is an API-layer role; at RLS they are not ``has_role('admin')``."""
    order_a = fixture_ids["orders"]["paid"]
    bootstrap = db.run(
        f"""
BEGIN;
INSERT INTO auth.users (id, email, created_at)
VALUES ('{MODERATOR_ONLY}', 'moderator-only@rls-audit.test', timezone('utc', now()))
ON CONFLICT (id) DO NOTHING;
INSERT INTO public.user_roles (user_id, role)
VALUES ('{MODERATOR_ONLY}', 'moderator')
ON CONFLICT (user_id, role) DO NOTHING;
COMMIT;
"""
    )
    assert bootstrap.ok, bootstrap.error
    peer = db.run_as(
        "authenticated",
        f"SELECT count(*)::int FROM public.orders WHERE id = '{order_a}';",
        user_id=MODERATOR_ONLY,
    )
    assert peer.ok and peer.rows[0] == "0"


def test_admin_can_read_foreign_order_positive_control(
    as_admin: RoleSession, fixture_ids: dict[str, Any]
) -> None:
    order_a = fixture_ids["orders"]["paid"]
    assert (
        _count(as_admin, f"SELECT count(*)::int FROM public.orders WHERE id = '{order_a}'") >= 1
    )


def test_cross_customer_cannot_read_peer_dispute(
    db: PgConn,
    as_other_customer: RoleSession,
    as_customer: RoleSession,
    fixture_ids: dict[str, Any],
) -> None:
    order_id = fixture_ids["orders"]["paid"]
    opener = fixture_ids["users"]["customer_a"]
    seed = db.run(
        f"""
BEGIN; SET LOCAL role service_role;
DELETE FROM public.disputes WHERE id = '{DISPUTE_PROBE}';
INSERT INTO public.disputes (id, order_id, opener_user_id, status)
VALUES ('{DISPUTE_PROBE}', '{order_id}', '{opener}', 'open');
COMMIT;
"""
    )
    assert seed.ok, seed.error
    try:
        assert (
            _count(
                as_customer,
                f"SELECT count(*)::int FROM public.disputes "
                f"WHERE id = '{DISPUTE_PROBE}'",
            )
            == 1
        )
        assert (
            _count(
                as_other_customer,
                f"SELECT count(*)::int FROM public.disputes WHERE id = '{DISPUTE_PROBE}'",
            )
            == 0
        )
    finally:
        db.run(f"BEGIN; DELETE FROM public.disputes WHERE id = '{DISPUTE_PROBE}'; COMMIT;")


def test_cross_customer_cannot_read_peer_return(
    db: PgConn,
    as_other_customer: RoleSession,
    as_customer: RoleSession,
    fixture_ids: dict[str, Any],
) -> None:
    order_item = fixture_ids["order_items"]["delivered"]
    seed = db.run(
        f"""
BEGIN; SET LOCAL role service_role;
DELETE FROM public.returns WHERE id = '{RETURN_PROBE}';
INSERT INTO public.returns (id, order_item_id, lane, status)
VALUES ('{RETURN_PROBE}', '{order_item}', 1, 'requested');
COMMIT;
"""
    )
    assert seed.ok, seed.error
    try:
        assert (
            _count(
                as_customer,
                f"SELECT count(*)::int FROM public.returns "
                f"WHERE id = '{RETURN_PROBE}'",
            )
            == 1
        )
        assert (
            _count(
                as_other_customer,
                f"SELECT count(*)::int FROM public.returns WHERE id = '{RETURN_PROBE}'",
            )
            == 0
        )
    finally:
        db.run(f"BEGIN; DELETE FROM public.returns WHERE id = '{RETURN_PROBE}'; COMMIT;")


def test_cross_customer_cannot_read_peer_in_app_notification(
    db: PgConn,
    as_other_customer: RoleSession,
    as_customer: RoleSession,
    fixture_ids: dict[str, Any],
) -> None:
    recipient = fixture_ids["users"]["customer_a"]
    seed = db.run(
        f"""
BEGIN; SET LOCAL role service_role;
DELETE FROM public.in_app_notifications WHERE id = '{NOTIFICATION_PROBE}';
INSERT INTO public.in_app_notifications (
  id, recipient_user_id, audience, type, i18n_key, dedupe_key
) VALUES (
  '{NOTIFICATION_PROBE}', '{recipient}', 'customer', 'order_paid',
  'notifications.inApp.customer.order_paid', 'audit-{NOTIFICATION_PROBE}'
);
COMMIT;
"""
    )
    assert seed.ok, seed.error
    try:
        assert (
            _count(
                as_customer,
                f"SELECT count(*)::int FROM public.in_app_notifications "
                f"WHERE id = '{NOTIFICATION_PROBE}'",
            )
            == 1
        )
        assert (
            _count(
                as_other_customer,
                f"SELECT count(*)::int FROM public.in_app_notifications "
                f"WHERE id = '{NOTIFICATION_PROBE}'",
            )
            == 0
        )
        tamper = as_other_customer.execute(
            f"UPDATE public.in_app_notifications SET read_at = now() "
            f"WHERE id = '{NOTIFICATION_PROBE}'"
        )
        assert tamper.ok
        still_unread = db.run(
            f"SELECT read_at IS NULL FROM public.in_app_notifications "
            f"WHERE id = '{NOTIFICATION_PROBE}'"
        )
        assert still_unread.ok and still_unread.rows[0] == "t"
    finally:
        db.run(
            f"BEGIN; DELETE FROM public.in_app_notifications "
            f"WHERE id = '{NOTIFICATION_PROBE}'; COMMIT;"
        )


def test_cross_customer_cannot_read_peer_web_push_subscription(
    db: PgConn,
    as_other_customer: RoleSession,
    as_customer: RoleSession,
    fixture_ids: dict[str, Any],
) -> None:
    owner = fixture_ids["users"]["customer_a"]
    endpoint = f"https://push.example/audit/{uuid.uuid4().hex}"
    seed = db.run(
        f"""
BEGIN; SET LOCAL role service_role;
DELETE FROM public.web_push_subscriptions WHERE id = '{WPS_PROBE}';
INSERT INTO public.web_push_subscriptions (
  id, user_id, audience, endpoint, p256dh, auth_secret
) VALUES (
  '{WPS_PROBE}', '{owner}', 'customer', '{endpoint}', 'p256dh-probe-value12', 'authprobe'
);
COMMIT;
"""
    )
    assert seed.ok, seed.error
    try:
        assert (
            _count(
                as_customer,
                f"SELECT count(*)::int FROM public.web_push_subscriptions WHERE id = '{WPS_PROBE}'",
            )
            == 1
        )
        assert (
            _count(
                as_other_customer,
                f"SELECT count(*)::int FROM public.web_push_subscriptions WHERE id = '{WPS_PROBE}'",
            )
            == 0
        )
        delete_peer = as_other_customer.execute(
            f"DELETE FROM public.web_push_subscriptions WHERE id = '{WPS_PROBE}'"
        )
        assert delete_peer.ok
        assert (
            _count(
                as_customer,
                f"SELECT count(*)::int FROM public.web_push_subscriptions WHERE id = '{WPS_PROBE}'",
            )
            == 1
        )
    finally:
        db.run(
            f"BEGIN; DELETE FROM public.web_push_subscriptions WHERE id = '{WPS_PROBE}'; COMMIT;"
        )


def test_cross_customer_cannot_read_peer_points_ledger_row(
    db: PgConn,
    as_other_customer: RoleSession,
    as_customer: RoleSession,
    fixture_ids: dict[str, Any],
) -> None:
    customer_a = fixture_ids["users"]["customer_a"]
    # points_ledger is append-only, so the seeded row cannot be removed: use a fresh id
    # per run. service_role has no INSERT grant, so seed as the owning login.
    points_id = str(uuid.uuid4())
    seed = db.run(
        f"""
INSERT INTO public.points_ledger (
  id, user_id, points, reason, idempotency_key
) VALUES (
  '{points_id}', '{customer_a}', 10, 'order_completed', 'audit:{points_id}'
);
"""
    )
    assert seed.ok, seed.error
    assert (
        _count(
            as_customer,
            f"SELECT count(*)::int FROM public.points_ledger WHERE id = '{points_id}'",
        )
        == 1
    )
    assert (
        _count(
            as_other_customer,
            f"SELECT count(*)::int FROM public.points_ledger WHERE id = '{points_id}'",
        )
        == 0
    )
    write = as_other_customer.execute(
        "INSERT INTO public.points_ledger (user_id, points, reason, idempotency_key) "
        f"VALUES ('{customer_a}', 1, 'order_completed', 'audit:evil')"
    )
    assert _is_permission_denied(write)


def test_anon_cannot_read_customer_scoped_tables(
    as_anon: RoleSession, fixture_ids: dict[str, Any]
) -> None:
    order_id = fixture_ids["orders"]["paid"]
    for sql in (
        "SELECT 1 FROM public.checkout_groups LIMIT 1",
        "SELECT 1 FROM public.order_items LIMIT 1",
        "SELECT 1 FROM public.disputes LIMIT 1",
        "SELECT 1 FROM public.in_app_notifications LIMIT 1",
        f"SELECT 1 FROM public.orders WHERE id = '{order_id}' LIMIT 1",
    ):
        result = as_anon.execute(sql)
        assert _is_permission_denied(result), sql