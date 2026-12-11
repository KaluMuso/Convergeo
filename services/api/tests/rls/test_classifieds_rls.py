"""Classifieds RLS failure paths (20261211140000)."""

from __future__ import annotations

import uuid

from tests.rls.conftest import PgConn, RoleSession

VENDOR_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
CUSTOMER_A = "11111111-1111-1111-1111-111111111111"
CUSTOMER_B = "22222222-2222-2222-2222-222222222222"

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
          id, vendor_id, listing_kind, status, title, description, price_ngwee,
          duplicate_fingerprint, published_at, expires_at
        ) VALUES (
          '{listing_id}', '{VENDOR_A}', 'property', 'live', 'House', 'Desc', 100,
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
          id, vendor_id, listing_kind, status, title, description, price_ngwee,
          duplicate_fingerprint, published_at, expires_at
        ) VALUES (
          '{listing_id}', '{VENDOR_A}', 'rental', 'live', 'Flat', 'Desc', 50000,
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
          id, vendor_id, listing_kind, status, title, description, price_ngwee,
          duplicate_fingerprint
        ) VALUES (
          '{listing_id}', '{VENDOR_A}', 'vehicle', 'draft', 'Car', 'Desc', 1,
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