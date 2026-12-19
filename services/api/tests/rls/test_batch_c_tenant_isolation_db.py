"""Batch C — tenant isolation for sensitive customer and vendor money/KYC rows.

Curated proofs (real row ids, not grant-level probes) that each tenant's
sensitive rows are invisible to the other customer, the other vendor, and to
anonymous sessions (orders, payments, refunds, addresses, payouts, KYC,
licences).

Uses the shared RLS harness in ``tests.rls.conftest`` (matrix demo seed plus
``RoleSession``). Extra synthetic rows are inserted as postgres and removed
after this module finishes.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pytest
from tests.rls.conftest import PgConn, RoleSession
from tests.rls.test_matrix import _is_permission_denied

# Synthetic fixture ids — not production data.
REFUND_CUSTOMER_A = "d1000000-0000-0000-0000-000000000001"
REFUND_CUSTOMER_B = "d1000000-0000-0000-0000-000000000002"
ADDRESS_CUSTOMER_B = "a0000000-0000-0000-0000-000000000002"
CHECKOUT_GROUP_CUSTOMER_B = "c1000000-0000-0000-0000-000000000099"
ORDER_CUSTOMER_B = "c2000000-0000-0000-0000-000000000099"
PAYMENT_CUSTOMER_B = "c4000000-0000-0000-0000-000000000099"
CUSTOMER_B_USER = "22222222-2222-2222-2222-222222222222"
KYC_VENDOR_A = "d2000000-0000-0000-0000-000000000001"
KYC_VENDOR_B = "d2000000-0000-0000-0000-000000000002"
LICENCE_VENDOR_A = "d3000000-0000-0000-0000-000000000001"
LICENCE_VENDOR_B = "d3000000-0000-0000-0000-000000000002"
PAYOUT_VENDOR_B = "d4000000-0000-0000-0000-000000000001"

SENSITIVE_TABLES_ANON_DENIED = (
    "orders",
    "payments",
    "refunds",
    "addresses",
    "payouts",
    "kyc_records",
    "vendor_licences",
)


@pytest.fixture(scope="module")
def batch_c_rows(
    db: PgConn, fixture_ids: dict[str, Any]
) -> Generator[dict[str, str], None, None]:
    shop_a = fixture_ids["vendors"]["shop_a"]
    shop_b = fixture_ids["vendors"]["shop_b"]
    order_paid = fixture_ids["orders"]["paid"]

    seed = db.run(
        f"""
BEGIN;
INSERT INTO public.addresses (id, user_id, label, landmark, lat, lng, phone)
VALUES (
  '{ADDRESS_CUSTOMER_B}', '{CUSTOMER_B_USER}', 'Office', 'CBD Kafue Rd', -15.42, 28.28,
  '+260972000002'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO public.checkout_groups (
  id, customer_id, idempotency_key, subtotal_ngwee, delivery_fee_ngwee, total_ngwee, status
) VALUES (
  '{CHECKOUT_GROUP_CUSTOMER_B}', '{CUSTOMER_B_USER}', 'batch-c-cg-b',
  85000, 0, 85000, 'completed'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO public.orders (
  id, checkout_group_id, vendor_id, customer_id, status, fulfilment, address_id
) VALUES (
  '{ORDER_CUSTOMER_B}', '{CHECKOUT_GROUP_CUSTOMER_B}', '{shop_b}', '{CUSTOMER_B_USER}',
  'confirmed', 'pickup', '{ADDRESS_CUSTOMER_B}'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO public.payments (
  id, checkout_group_id, provider, rail, lenco_reference, amount_ngwee, status
) VALUES (
  '{PAYMENT_CUSTOMER_B}', '{CHECKOUT_GROUP_CUSTOMER_B}', 'lenco', 'mtn',
  'pay-batch-c-b', 85000, 'success'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO public.refunds (
  id, order_id, lane, amount_ngwee, status, source_key, breakdown
) VALUES (
  '{REFUND_CUSTOMER_B}', '{ORDER_CUSTOMER_B}', 1, 10000, 'pending',
  'batch-c-refund-b', '{{}}'::jsonb
) ON CONFLICT (id) DO NOTHING;

INSERT INTO public.refunds (
  id, order_id, lane, amount_ngwee, status, source_key, breakdown
) VALUES (
  '{REFUND_CUSTOMER_A}', '{order_paid}', 1, 50000, 'pending',
  'batch-c-refund-a', '{{}}'::jsonb
) ON CONFLICT (id) DO NOTHING;

INSERT INTO public.kyc_records (id, vendor_id, tier, status)
VALUES
  ('{KYC_VENDOR_A}', '{shop_a}', 2, 'pending'),
  ('{KYC_VENDOR_B}', '{shop_b}', 2, 'pending')
ON CONFLICT (id) DO NOTHING;

INSERT INTO public.payouts (
  id, vendor_id, amount_ngwee, rail, lenco_reference, status
) VALUES (
  '{PAYOUT_VENDOR_B}', '{shop_b}', 120000, 'mtn', 'po-batch-c-b', 'paid'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO public.vendor_licences (
  id, vendor_id, regulated_class, regulator, licence_number, expires_on, status
) VALUES
  (
    '{LICENCE_VENDOR_A}', '{shop_a}', 'general', 'PACRA',
    'SYNTH-LIC-A-0001', current_date + interval '365 days', 'pending'
  ),
  (
    '{LICENCE_VENDOR_B}', '{shop_b}', 'general', 'PACRA',
    'SYNTH-LIC-B-0001', current_date + interval '365 days', 'pending'
  )
ON CONFLICT (id) DO NOTHING;
COMMIT;
"""
    )
    assert seed.ok, seed.error

    yield {
        "refund": REFUND_CUSTOMER_A,
        "kyc_a": KYC_VENDOR_A,
        "kyc_b": KYC_VENDOR_B,
        "licence_a": LICENCE_VENDOR_A,
        "licence_b": LICENCE_VENDOR_B,
        "payout_a": fixture_ids["payouts"]["vendor_a"],
        "payout_b": PAYOUT_VENDOR_B,
    }

    cleanup = db.run(
        f"""
BEGIN;
DELETE FROM public.refunds
 WHERE id IN ('{REFUND_CUSTOMER_A}', '{REFUND_CUSTOMER_B}');
DELETE FROM public.payments WHERE id = '{PAYMENT_CUSTOMER_B}';
DELETE FROM public.orders WHERE id = '{ORDER_CUSTOMER_B}';
DELETE FROM public.checkout_groups WHERE id = '{CHECKOUT_GROUP_CUSTOMER_B}';
DELETE FROM public.addresses WHERE id = '{ADDRESS_CUSTOMER_B}';
DELETE FROM public.vendor_licences
 WHERE id IN ('{LICENCE_VENDOR_A}', '{LICENCE_VENDOR_B}');
DELETE FROM public.kyc_records WHERE id IN ('{KYC_VENDOR_A}', '{KYC_VENDOR_B}');
DELETE FROM public.payouts WHERE id = '{PAYOUT_VENDOR_B}';
COMMIT;
"""
    )
    assert cleanup.ok, cleanup.error


def _peer_cannot_read_row(session: RoleSession, table: str, row_id: str) -> None:
    result = session.execute(
        f"SELECT count(*)::int FROM public.{table} WHERE id = '{row_id}'"
    )
    assert result.ok, result.error
    assert result.rows[0] == "0", f"{session.persona} saw {table} row {row_id}"


@pytest.mark.usefixtures("batch_c_rows")
@pytest.mark.parametrize(
    ("table", "row_key"),
    [
        ("orders", "paid"),
        ("payments", "paid"),
        ("addresses", "customer_a_home"),
    ],
)
def test_customer_b_cannot_read_customer_a_rows(
    as_other_customer: RoleSession,
    fixture_ids: dict[str, Any],
    table: str,
    row_key: str,
) -> None:
    row_id = fixture_ids[table][row_key]
    _peer_cannot_read_row(as_other_customer, table, row_id)


@pytest.mark.usefixtures("batch_c_rows")
def test_customer_b_cannot_read_customer_a_refund(
    as_other_customer: RoleSession,
) -> None:
    _peer_cannot_read_row(as_other_customer, "refunds", REFUND_CUSTOMER_A)


@pytest.mark.usefixtures("batch_c_rows")
@pytest.mark.parametrize(
    ("table", "row_id"),
    [
        ("orders", ORDER_CUSTOMER_B),
        ("payments", PAYMENT_CUSTOMER_B),
        ("addresses", ADDRESS_CUSTOMER_B),
        ("refunds", REFUND_CUSTOMER_B),
    ],
)
def test_customer_a_cannot_read_customer_b_rows(
    as_customer: RoleSession,
    table: str,
    row_id: str,
) -> None:
    _peer_cannot_read_row(as_customer, table, row_id)


@pytest.mark.usefixtures("batch_c_rows")
def test_vendor_b_cannot_read_vendor_a_payout(
    as_other_vendor: RoleSession,
    batch_c_rows: dict[str, str],
) -> None:
    _peer_cannot_read_row(as_other_vendor, "payouts", batch_c_rows["payout_a"])


@pytest.mark.usefixtures("batch_c_rows")
def test_vendor_b_cannot_read_vendor_a_kyc(
    as_other_vendor: RoleSession,
    batch_c_rows: dict[str, str],
) -> None:
    _peer_cannot_read_row(as_other_vendor, "kyc_records", batch_c_rows["kyc_a"])


@pytest.mark.usefixtures("batch_c_rows")
def test_vendor_b_cannot_read_vendor_a_licence(
    as_other_vendor: RoleSession,
    batch_c_rows: dict[str, str],
) -> None:
    _peer_cannot_read_row(as_other_vendor, "vendor_licences", batch_c_rows["licence_a"])


@pytest.mark.usefixtures("batch_c_rows")
@pytest.mark.parametrize(
    ("table", "row_key"),
    [
        ("payouts", "payout_b"),
        ("kyc_records", "kyc_b"),
        ("vendor_licences", "licence_b"),
    ],
)
def test_vendor_a_cannot_read_vendor_b_rows(
    as_vendor: RoleSession,
    batch_c_rows: dict[str, str],
    table: str,
    row_key: str,
) -> None:
    _peer_cannot_read_row(as_vendor, table, batch_c_rows[row_key])


@pytest.mark.usefixtures("batch_c_rows")
@pytest.mark.parametrize("table", SENSITIVE_TABLES_ANON_DENIED)
def test_anonymous_cannot_read_sensitive_rows(
    as_anon: RoleSession,
    table: str,
) -> None:
    result = as_anon.execute(f"SELECT 1 FROM public.{table} LIMIT 1")
    assert _is_permission_denied(result), f"anon read {table}: {result.error}"