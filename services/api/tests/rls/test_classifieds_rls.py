"""Classifieds RLS failure paths (20261212110000)."""

from __future__ import annotations

import uuid

import pytest

from tests.rls.conftest import PgConn, RoleSession

VENDOR_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
VENDOR_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
CUSTOMER_A = "11111111-1111-1111-1111-111111111111"
CUSTOMER_B = "22222222-2222-2222-2222-222222222222"
VENDOR_OWNER_A = "33333333-3333-3333-3333-333333333333"
VENDOR_OWNER_B = "44444444-4444-4444-4444-444444444444"
REPORTER_1 = "aaaaaaaa-aaaa-aaaa-aaaa-000000000001"
REPORTER_2 = "aaaaaaaa-aaaa-aaaa-aaaa-000000000002"
REPORTER_3 = "aaaaaaaa-aaaa-aaaa-aaaa-000000000003"


def _seller_handle(listing_id: str) -> str:
    return "cls_" + listing_id.replace("-", "")[:12]


def _enable_classifieds(db: PgConn) -> None:
    result = db.run(
        "UPDATE public.feature_flags SET enabled = true WHERE flag = 'classifieds_live';"
    )
    assert result.ok, result.error


def _classifieds_tables_present(db: PgConn) -> bool:
    result = db.run(
        "SELECT to_regclass('public.classified_listings') IS NOT NULL "
        "AND to_regclass('public.classified_listing_contacts') IS NOT NULL;"
    )
    return result.ok and result.rows == ["t"]


@pytest.fixture(autouse=True)
def _require_classifieds_schema(db: PgConn) -> None:
    if not _classifieds_tables_present(db):
        pytest.skip("classifieds migration not applied on RLS database")

TABLES = (
    "classified_listings",
    "classified_listing_contacts",
    "classified_enquiries",
    "classified_viewings",
    "classified_reports",
)


def test_classified_tables_force_rls(db: PgConn) -> None:
    quoted = ",".join(f"'{t}'" for t in TABLES)
    result = db.run(
        f"""
        SELECT c.relname
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r'
          AND c.relname IN ({quoted})
          AND (NOT c.relrowsecurity OR NOT c.relforcerowsecurity)
        """
    )
    assert result.ok and result.rows == [], f"missing FORCE RLS: {result.rows}"


def test_contact_table_invisible_to_clients(db: PgConn, as_customer: RoleSession) -> None:
    listing_id = str(uuid.uuid4())
    insert = db.run(
        f"""
        BEGIN;
        INSERT INTO public.classified_listings (
          id, vendor_id, seller_handle, listing_kind, status, title, description, price_ngwee,
          duplicate_fingerprint, published_at, expires_at
        ) VALUES (
          '{listing_id}', '{VENDOR_A}', '{_seller_handle(listing_id)}', 'property', 'live',
          'House', 'Desc', 100,
          md5('x'), timezone('utc', now()), timezone('utc', now()) + interval '1 day'
        );
        INSERT INTO public.classified_listing_contacts (listing_id, seller_phone_e164)
        VALUES ('{listing_id}', '+260971234567');
        COMMIT;
        """
    )
    assert insert.ok, insert.error
    try:
        result = as_customer.execute(
            f"SELECT seller_phone_e164 FROM public.classified_listing_contacts "
            f"WHERE listing_id = '{listing_id}'"
        )
        assert not result.ok or result.rows == []
    finally:
        db.run(f"DELETE FROM public.classified_listings WHERE id = '{listing_id}'")


def test_customer_cannot_read_other_customers_enquiry(
    db: PgConn,
    as_customer: RoleSession,
) -> None:
    listing_id = str(uuid.uuid4())
    enquiry_id = str(uuid.uuid4())
    seed = db.run(
        f"""
        BEGIN;
        INSERT INTO public.classified_listings (
          id, vendor_id, seller_handle, listing_kind, status, title, description, price_ngwee,
          duplicate_fingerprint, published_at, expires_at
        ) VALUES (
          '{listing_id}', '{VENDOR_A}', '{_seller_handle(listing_id)}', 'rental', 'live',
          'Flat', 'Desc', 50000,
          md5('y'), timezone('utc', now()), timezone('utc', now()) + interval '1 day'
        );
        INSERT INTO public.classified_enquiries (id, listing_id, customer_id, message)
        VALUES ('{enquiry_id}', '{listing_id}', '{CUSTOMER_B}', 'Hello');
        COMMIT;
        """
    )
    assert seed.ok, seed.error
    try:
        result = as_customer.execute(
            f"SELECT id FROM public.classified_enquiries WHERE id = '{enquiry_id}'"
        )
        assert result.ok and result.rows == []
    finally:
        db.run(f"DELETE FROM public.classified_listings WHERE id = '{listing_id}'")


def test_anon_does_not_see_draft_listing(db: PgConn, as_anon: RoleSession) -> None:
    listing_id = str(uuid.uuid4())
    seed = db.run(
        f"""
        INSERT INTO public.classified_listings (
          id, vendor_id, seller_handle, listing_kind, status, title, description, price_ngwee,
          duplicate_fingerprint
        ) VALUES (
          '{listing_id}', '{VENDOR_A}', '{_seller_handle(listing_id)}', 'vehicle', 'draft',
          'Car', 'Desc', 1,
          md5('z')
        );
        """
    )
    assert seed.ok, seed.error
    try:
        result = as_anon.execute(
            f"SELECT id FROM public.classified_listings WHERE id = '{listing_id}'"
        )
        assert result.ok and result.rows == []
    finally:
        db.run(f"DELETE FROM public.classified_listings WHERE id = '{listing_id}'")


def test_verified_vendor_gate_rejects_suspended_vendor_publish(db: PgConn) -> None:
    _enable_classifieds(db)
    listing_id = str(uuid.uuid4())
    try:
        db.run(f"UPDATE public.vendors SET status = 'suspended' WHERE id = '{VENDOR_A}';")
        insert = db.run(
            f"""
            INSERT INTO public.classified_listings (
              id, vendor_id, seller_handle, listing_kind, status, title, description, price_ngwee,
              duplicate_fingerprint
            ) VALUES (
              '{listing_id}', '{VENDOR_A}', '{_seller_handle(listing_id)}', 'property', 'draft',
              'House', 'Desc', 100,
              md5('verify-gate-suspend')
            );
            """
        )
        assert insert.ok, insert.error
        publish = db.run(
            f"""
            SELECT public.classified_transition_listing(
              '{listing_id}'::uuid, 'live', '{VENDOR_OWNER_A}'::uuid
            );
            """
        )
        assert not publish.ok
        assert publish.error and "classifieds:vendor_not_verified" in publish.error
    finally:
        db.run(f"DELETE FROM public.classified_listings WHERE id = '{listing_id}';")
        db.run(f"UPDATE public.vendors SET status = 'active' WHERE id = '{VENDOR_A}';")


def test_verified_vendor_gate_rejects_stale_kyc_on_upsert(db: PgConn) -> None:
    _enable_classifieds(db)
    kyc_old = str(uuid.uuid4())
    kyc_new = str(uuid.uuid4())
    try:
        seed = db.run(
            f"""
            BEGIN;
            INSERT INTO public.kyc_records (
              id, vendor_id, tier, doc_storage_paths, status, created_at
            ) VALUES
              ('{kyc_old}', '{VENDOR_B}', 1, '{{}}', 'approved',
               timezone('utc', now()) - interval '2 days'),
              ('{kyc_new}', '{VENDOR_B}', 1, '{{}}', 'rejected',
               timezone('utc', now()) - interval '1 hour');
            COMMIT;
            """
        )
        assert seed.ok, seed.error
        verified = db.run(
            f"SELECT private.classified_vendor_verified('{VENDOR_B}'::uuid);"
        )
        assert verified.ok and verified.rows == ["f"]
        upsert = db.run(
            f"""
            SELECT public.classified_upsert_listing(
              null, '{VENDOR_B}'::uuid, '{VENDOR_OWNER_B}'::uuid,
              'rental', 'Flat', 'Desc', 1,
              null, null, null, null, null, '{{}}'::jsonb
            );
            """
        )
        assert not upsert.ok
        assert upsert.error and "classifieds:vendor_not_verified" in upsert.error
    finally:
        db.run(
            f"DELETE FROM public.kyc_records WHERE id IN ('{kyc_old}', '{kyc_new}');"
        )


def test_reports_hide_live_listing_after_weight_threshold(db: PgConn) -> None:
    _enable_classifieds(db)
    listing_id = str(uuid.uuid4())
    try:
        for reporter_id, email in (
            (REPORTER_1, "cls-r1@example.com"),
            (REPORTER_2, "cls-r2@example.com"),
            (REPORTER_3, "cls-r3@example.com"),
        ):
            seed_user = db.run(
                f"""
                INSERT INTO auth.users (id, email) VALUES ('{reporter_id}', '{email}')
                ON CONFLICT (id) DO NOTHING;
                INSERT INTO public.profiles (id, display_name, created_at)
                VALUES (
                  '{reporter_id}', 'Reporter',
                  timezone('utc', now()) - interval '30 days'
                )
                ON CONFLICT (id) DO UPDATE
                  SET created_at = timezone('utc', now()) - interval '30 days';
                """
            )
            assert seed_user.ok, seed_user.error
        seed_listing = db.run(
            f"""
            INSERT INTO public.classified_listings (
              id, vendor_id, seller_handle, listing_kind, status, title, description, price_ngwee,
              duplicate_fingerprint, published_at, expires_at
            ) VALUES (
              '{listing_id}', '{VENDOR_A}', '{_seller_handle(listing_id)}', 'vehicle', 'live',
              'Car', 'Desc', 1,
              md5('reports-weight'), timezone('utc', now()),
              timezone('utc', now()) + interval '1 day'
            );
            """
        )
        assert seed_listing.ok, seed_listing.error
        for reporter_id in (REPORTER_1, REPORTER_2, REPORTER_3):
            report = db.run(
                f"""
                SELECT public.classified_report_listing(
                  '{listing_id}'::uuid, '{reporter_id}'::uuid, 'Scam listing'
                );
                """
            )
            assert report.ok, report.error
        status = db.run(
            f"SELECT status FROM public.classified_listings WHERE id = '{listing_id}';"
        )
        assert status.ok and status.rows == ["hidden_pending_review"]
    finally:
        db.run(f"DELETE FROM public.classified_reports WHERE listing_id = '{listing_id}';")
        db.run(f"DELETE FROM public.classified_listings WHERE id = '{listing_id}';")


def test_report_on_hidden_listing_is_no_op(db: PgConn) -> None:
    _enable_classifieds(db)
    listing_id = str(uuid.uuid4())
    try:
        db.run(
            f"""
            INSERT INTO auth.users (id, email) VALUES ('{REPORTER_1}', 'cls-r1@example.com')
            ON CONFLICT (id) DO NOTHING;
            INSERT INTO public.profiles (id, display_name, created_at)
            VALUES (
              '{REPORTER_1}', 'Reporter', timezone('utc', now()) - interval '30 days'
            )
            ON CONFLICT (id) DO UPDATE
              SET created_at = timezone('utc', now()) - interval '30 days';
            """
        )
        seed = db.run(
            f"""
            INSERT INTO public.classified_listings (
              id, vendor_id, seller_handle, listing_kind, status, title, description, price_ngwee,
              duplicate_fingerprint, report_count
            ) VALUES (
              '{listing_id}', '{VENDOR_A}', '{_seller_handle(listing_id)}', 'property',
              'hidden_pending_review',
              'Hidden', 'Desc', 1, md5('hidden-report'), 3
            );
            """
        )
        assert seed.ok, seed.error
        call = db.run(
            f"""
            SELECT public.classified_report_listing(
              '{listing_id}'::uuid, '{REPORTER_1}'::uuid, 'Late report'
            );
            """
        )
        assert call.ok, call.error
        count = db.run(
            f"SELECT count(*) FROM public.classified_reports WHERE listing_id = '{listing_id}';"
        )
        assert count.ok and count.rows == ["0"]
        report_count = db.run(
            f"SELECT report_count FROM public.classified_listings WHERE id = '{listing_id}';"
        )
        assert report_count.ok and report_count.rows == ["3"]
    finally:
        db.run(f"DELETE FROM public.classified_listings WHERE id = '{listing_id}';")


def test_vendor_owner_cannot_report_own_listing(db: PgConn) -> None:
    _enable_classifieds(db)
    listing_id = str(uuid.uuid4())
    try:
        seed = db.run(
            f"""
            INSERT INTO public.classified_listings (
              id, vendor_id, seller_handle, listing_kind, status, title, description, price_ngwee,
              duplicate_fingerprint, published_at, expires_at
            ) VALUES (
              '{listing_id}', '{VENDOR_A}', '{_seller_handle(listing_id)}', 'property', 'live',
              'House', 'Desc', 100,
              md5('self-report'), timezone('utc', now()),
              timezone('utc', now()) + interval '1 day'
            );
            """
        )
        assert seed.ok, seed.error
        report = db.run(
            f"""
            SELECT public.classified_report_listing(
              '{listing_id}'::uuid, '{VENDOR_OWNER_A}'::uuid, 'Own listing'
            );
            """
        )
        assert not report.ok
        assert report.error and "classifieds:forbidden" in report.error
    finally:
        db.run(f"DELETE FROM public.classified_listings WHERE id = '{listing_id}';")


def test_anon_live_listing_visible_without_contact_phone(
    db: PgConn,
    as_anon: RoleSession,
) -> None:
    _enable_classifieds(db)
    listing_id = str(uuid.uuid4())
    try:
        seed = db.run(
            f"""
            BEGIN;
            INSERT INTO public.classified_listings (
              id, vendor_id, seller_handle, listing_kind, status, title, description, price_ngwee,
              duplicate_fingerprint, published_at, expires_at
            ) VALUES (
              '{listing_id}', '{VENDOR_A}', '{_seller_handle(listing_id)}', 'property', 'live',
              'House', 'Desc', 100,
              md5('public-phone'), timezone('utc', now()),
              timezone('utc', now()) + interval '1 day'
            );
            INSERT INTO public.classified_listing_contacts (listing_id, seller_phone_e164)
            VALUES ('{listing_id}', '+260971234567');
            COMMIT;
            """
        )
        assert seed.ok, seed.error
        listing = as_anon.execute(
            f"SELECT id FROM public.classified_listings WHERE id = '{listing_id}'"
        )
        assert listing.ok and len(listing.rows) == 1
        contacts = as_anon.execute(
            f"SELECT seller_phone_e164 FROM public.classified_listing_contacts "
            f"WHERE listing_id = '{listing_id}'"
        )
        assert contacts.ok and contacts.rows == []
    finally:
        db.run(f"DELETE FROM public.classified_listings WHERE id = '{listing_id}';")


def test_flag_off_hides_live_listing_from_anon(db: PgConn, as_anon: RoleSession) -> None:
    listing_id = str(uuid.uuid4())
    try:
        db.run(
            "UPDATE public.feature_flags SET enabled = false WHERE flag = 'classifieds_live';"
        )
        seed = db.run(
            f"""
            INSERT INTO public.classified_listings (
              id, vendor_id, seller_handle, listing_kind, status, title, description, price_ngwee,
              duplicate_fingerprint, published_at, expires_at
            ) VALUES (
              '{listing_id}', '{VENDOR_A}', '{_seller_handle(listing_id)}', 'property', 'live',
              'House', 'Desc', 100,
              md5('flag-off'), timezone('utc', now()),
              timezone('utc', now()) + interval '1 day'
            );
            """
        )
        assert seed.ok, seed.error
        result = as_anon.execute(
            f"SELECT id FROM public.classified_listings WHERE id = '{listing_id}'"
        )
        assert result.ok and result.rows == []
    finally:
        db.run(f"DELETE FROM public.classified_listings WHERE id = '{listing_id}';")
        db.run(
            "UPDATE public.feature_flags SET enabled = false WHERE flag = 'classifieds_live';"
        )