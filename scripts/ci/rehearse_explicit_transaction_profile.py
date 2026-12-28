#!/usr/bin/env python3
"""Prove five immutable transaction migrations in the existing typegen stack.

This runner has no hosted mode or caller-supplied connection string. It starts
the marked disposable Supabase workdir, uses only its fixed loopback database,
and restores the complete source copy before the job's normal full reset.
Only source copies in that temporary workdir are hidden; repository SQL bytes
are never rewritten. All raw SQL, ledger values, and subprocess logs stay in
memory and are never printed or uploaded.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import tomllib
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from typing import Iterator

from explicit_transaction_boundary import (
    BOUND_FILES,
    Boundary,
    BoundaryError,
    parse_bound_file,
    verify_disposable_prefix,
)

ROOT = Path(__file__).resolve().parents[2]
FIRST = next(iter(BOUND_FILES))
LAST = next(reversed(BOUND_FILES))
PROJECT = "vergeo5-typegen"
# Exact reviewed migrations after the last explicit-transaction bound file.
REVIEWED_SUFFIX = (
    "20261006160000_service_table_acl_hardening.sql",
    "20261009100000_configurable_admin_roles.sql",
    "20261009110000_cart_add_idempotency.sql",
    "20261009124801_otp_replay_reservation.sql",
    "20261011120000_intake_class_a_insert_atomic.sql",
    "20261107120000_listing_variants_cart_orders.sql",
    "20261107130000_seed_ledger_accounts.sql",
    "20261107140000_reconcile_approve_kyc_vendor.sql",
    "20261107150000_prepaid_settlement_platform_fee_leg.sql",
    "20261107160000_cart_variant_atomic_paths.sql",
    # #766 feed/retention, #765 brand theme, #768 courier dispatch, #767 Ask quotas.
    "20261108100000_home_feed_sections.sql",
    "20261108110000_retention_foundations.sql",
    "20261108120000_vendor_brand_theme.sql",
    "20261109100000_courier_dispatch_v1.sql",
    "20261109120000_ask_vergeo_daily_quota.sql",
    # Pilot fixes (#777): Band B fallback zone, server-authoritative fulfilment,
    # stock release on cancel.
    "20261113060000_delivery_fallback_zone_band_b.sql",
    "20261113070000_checkout_fulfilment_choices.sql",
    "20261113071000_order_cancel_stock_release.sql",
    # Pilot money/dispatch fixes: delivery_revenue ledger account kind + seed (additive).
    "20261113120500_delivery_revenue_ledger_account.sql",
    # In-app notification center tables + triggers (additive, reversible).
    "20261113130000_in_app_notifications.sql",
    # Rate-limit scope constraint re-sync: notification/checkout-group scopes (additive, reversible).
    "20261114050000_rate_counter_scope_constraint_sync.sql",
    # Listing fulfilment options + Class D may be sold new (additive, reversible).
    "20261115090000_listing_fulfilment_options_class_d_any_condition.sql",
    # W8 bundles & offers: offers/offer_items/gift reservations + order_items snapshot (additive, reversible).
    "20261115120000_bundles_offers.sql",
    # Events collaboration: requests, audit, splits, organiser opt-in (additive, reversible).
    "20261115130000_event_collaboration.sql",
    # Events collaboration rate-limit scopes (additive, reversible).
    "20261115130100_event_collaboration_rate_scopes.sql",
    # Analytics/RBAC audit S1: admin read-only on money tables (additive).
    "20261115140000_admin_money_tables_read_only.sql",
    # Admin governance: D1 admin writes read-only; permissions, audit, consent (additive).
    "20261115140100_admin_direct_writes_read_only.sql",
    "20261115140200_admin_governance_audit_consent.sql",
    # Analytics v2 (Intelligence 1A/1B, flags default off): additive tables/functions.
    "20261115150000_analytics_v2_foundation.sql",
    "20261115150100_analytics_rollups.sql",
    "20261115150200_analytics_commercial.sql",
    "20261115150300_analytics_search_sessions.sql",
    "20261115150400_analytics_lusaka_day.sql",
    "20261115150500_analytics_search_daily_retention.sql",
    "20261115150600_analytics_session_links.sql",
    # Pay at the door: door payment tables + suspense account (additive, flag off).
    "20261115200000_pay_at_door.sql",
    # Event ticket integrity: sold-ticket validity, promo limit, organiser advance receivable (additive).
    "20261115210000_event_ticket_integrity.sql",
    # Business Home: offers + section flags, default off (additive, reversible).
    "20261115235500_business_home_offers_flag.sql",
    "20261115235600_business_home_section_flags.sql",
    # Unified cart slice 1: event tickets in the cart + order lanes (additive, reversible).
    "20261116090000_unified_cart_event_tickets.sql",
    # Coupons, gift orders, birthday greetings (additive; flags default off).
    "20261116100000_coupons_gifts_birthdays.sql",
    # Coupons: collection net of the coupon + coupon_funding leg (additive).
    "20261116100100_collection_coupon_funding.sql",
    # Vendor listing plans + least(KYC, plan) admission guard (additive, reversible).
    "20261116110000_vendor_plans.sql",
    # Shared canonical photos + sha256 dedup (additive, reversible).
    "20261116110100_shared_canonical_photos.sql",
    # Free events + free services: RSVP anchor, free bookings, money guards (additive, reversible).
    "20261116130000_free_events_services.sql",
    # Multi-branch businesses: business -> shops, branch review, anti-dup (additive, flag off).
    "20261117000000_multi_branch_businesses.sql",
    # Unpaid-order auto-cancel window config row (additive, reversible).
    "20261117010000_unpaid_order_cancel_hours.sql",
    # Convergeo Points ledger + weekly seller digest, default off (additive, reversible).
    "20261117010100_loyalty_points.sql",
    "20261117010200_vendor_weekly_digest.sql",
    # In-app rows for never-silent lifecycle templates (additive, reversible).
    "20261117010300_in_app_never_silent_events.sql",
    # Plan limits on active listings, trials, paid extras (additive, reversible).
    "20261117020000_plan_limits_trials_extras.sql",
    # Logistics phase 1: dispatch attempts/returns/custody, delivery funding, permissions;
    # intercity reference rate cards (additive).
    "20261122100000_logistics_phase1.sql",
    "20261122100100_intercity_rate_cards.sql",
    # Area-pair delivery pricing: areas, area_distances (estimate), shadow log,
    # address area/type, settings; seed of 63 Lusaka areas (additive).
    "20261122100200_delivery_area_pricing.sql",
    "20261122100300_delivery_areas_seed.sql",
    # Web Push delivery queue + flag-gated enqueue trigger (additive, reversible).
    "20261123090000_web_push_deliveries.sql",
    # Admin catalog control holds + typed ad targets (additive, documented down).
    "20261123100000_catalog_moderation_holds_and_ad_targets.sql",
    # Clips pilot allowlist + service packages (additive).
    "20261124090000_clip_pilot_allowlist.sql",
    "20261124090100_service_packages.sql",
    # T8 social contacts, requests, blocks and 1:1 chat (additive, documented down).
    "20261124120000_social_contacts.sql",
    # Ask Vergeo service-role checks use auth.role() (rewrite in place, no down).
    "20261126190000_ask_service_role_auth_role.sql",
    # Ask Vergeo answer log + auditor findings (additive tables, trigger-based admin alert).
    "20261127090000_ask_answer_log_audit.sql",
    # Vendor sourcing hub: supplier types, made-in-Zambia flag, import requests (additive, documented down).
    "20261127100000_vendor_sourcing_hub.sql",
    # Service packages become an open ordered list, cap 10 (additive, documented down).
    "20261127120000_service_packages_open_list.sql",
    # Admin-controlled catalog taxonomy (additive, documented down).
    "20261127130000_catalog_taxonomy_admin_control.sql",
    # Event archetype templates: events.archetype + archetype_details (additive, documented down).
    "20261127150000_event_archetypes.sql",
    # Lock vendor payout columns + client dispute/return inserts (additive).
    "20261128000000_lock_vendor_payout_columns_and_client_inserts.sql",
    # Service archetypes + validated attribute blobs (additive, documented down).
    "20261128090000_service_archetypes.sql",
    # Seed archetype service verticals into the admin-controlled taxonomy (additive, idempotent).
    "20261128100000_service_categories_archetype_seed.sql",
    # Vendor free-delivery terms + minimum order + audit triggers (additive, atomic).
    "20261128120000_vendor_delivery_terms_audit.sql",
    # Admin category icon / banner / banner copy (additive table, documented down).
    "20261128190000_category_presentations.sql",
    # Vendor mobile app: push device tokens + per-vendor barcode (additive, documented down).
    "20261129090000_vendor_devices_barcode.sql",
    # Vendor bulk price edit: audit tables + atomic apply function (additive, documented down).
    "20261129100000_vendor_price_change_batches.sql",
    # One-time scrub of plaintext pickup PINs/QR tokens in the outbox (data-only, irreversible).
    "20261129110000_scrub_pickup_pin_outbox.sql",
    # S12: revoke client EXECUTE on 2 definer helpers + pin search_path (additive, documented down).
    "20261129180000_sec_s12_function_hardening.sql",
    # Pilot: services/events 'coming soon' flags, default OFF (additive, documented down).
    "20261129200000_pilot_services_events_flags.sql",
    # Reauth + API rate-limit scopes registered in the manifest (additive, documented down).
    "20261201130000_register_missing_rate_scopes.sql",
    # QA1-005: block owner writes to profiles.phone (additive, documented down).
    "20261201140000_block_owner_profile_phone_writes.sql",
    # QA1-005: pilot contact phone on checkout_groups + flag, OFF (additive, documented down).
    "20261201150000_checkout_contact_phone.sql",
    # Bundle booking guard: SQL row-lock write + booking filter (additive, documented down).
    "20261205100000_bundle_offer_guarded_write.sql",
    # Admin category AI assist: flag OFF, cost log, spend guard (additive, documented down).
    "20261205110000_admin_category_ai_assist.sql",
    # Service/event slug-keyed category presentations (additive, documented down).
    "20261205120000_taxonomy_slug_presentations.sql",
    # Revoke browser-role writes on audit/role tables (#1196; documented down).
    "20261206040000_revoke_client_writes_audit_and_roles.sql",
    # RLS helper functions moved to private schema; public RPC closed (additive, documented down).
    "20261206050000_rls_helper_functions_private_schema.sql",
    # Listing AI assist: text budget, vendor quota, suggestion audit (additive).
    "20261206130000_ai_assist_text_budget.sql",
    # Review submit: service-role insert passes trigger (additive, documented down).
    "20261206140000_reviews_service_role_insert.sql",
    # ZRA: vendor TPIN + order Smart Invoice no (additive, documented down).
    "20261210000000_vendor_tpin_order_smart_invoice_no.sql",
    # Founding-vendor offer: per-vendor commission override (additive, documented down).
    "20261211150000_vendor_commission_overrides.sql",
    # WhatsApp opt-in timestamp on profiles (additive, documented down).
    "20261212000000_whatsapp_opt_in_timestamp.sql",
    # Shop sticker QR flag row (additive, documented down).
    "20261212010000_shop_sticker_flag.sql",
    # Drop leftover A4-merge rollback snapshot table (not reversible, documented).
    "20261212020000_drop_rb_a4_merge_snapshot.sql",
    # P0 revoke browser-role access to vendor private columns (reversal documented).
    "20261212030000_lock_vendor_private_columns_from_browser_roles.sql",
    # COD typed-phone pilot flag (additive, documented down).
    "20261212170000_cod_unverified_contact_phone_flag.sql",
    # Trial clock starts at shop approval (additive, documented down).
    "20261212180000_trial_starts_at_shop_approval.sql",
    # Revoke browser-role access to vendor_locations.phone_e164 (reversal documented).
    "20261212190000_lock_vendor_location_phone_from_browser_roles.sql",
    # Product Q&A questions start pending (additive, documented down).
    "20261214180000_product_questions_pending_status.sql",
    "20261214200000_pilot_hide_feature_flags.sql",
    "20261219200000_vendor_business_archetypes_transporter_institution.sql",
    # Wholesale buyer flag (seeded OFF; documented down).
    "20261220120000_wholesale_buyer_flag.sql",
    "20261221220000_whatsapp_otp_send_limit.sql",
    # WhatsApp vendor safeguards (service-only tables; documented down).
    "20261222161000_whatsapp_vendor_safeguards.sql",
    "20261222170000_whatsapp_inbound_messages.sql",
    "20261222172000_private_artifacts_bucket.sql",
    "20261222173000_cod_phone_confirm_before_dispatch.sql",
    "20261222175000_backup_reader_role.sql",
    "20261222180000_vendor_business_tpin_unique.sql",
    "20261223220000_lock_marketing_email_evidence.sql",
    "20261223221000_qa_flags_one_per_user.sql",
    "20261225100000_browser_read_columns_for_review_and_activity.sql",
    "20261225110000_browser_access_follows_the_apps.sql",
)
CONTAINER = "supabase_db_vergeo5-typegen"
NETWORK = "supabase_network_vergeo5-typegen"
NETWORK_BIND_OPTION = "com.docker.network.bridge.host_binding_ipv4"
NETWORK_OWNER_LABEL = "org.convergeo.typegen.disposable"
IMAGE = "public.ecr.aws/supabase/postgres:17.6.1.143"
# Supabase CLI v2.109.1 falls back to this official mirror when ECR is slow or
# unreachable; same tag, same bytes, different registry name.
IMAGE_MIRROR = "ghcr.io/supabase/postgres:17.6.1.143"
ACCEPTED_IMAGES = (IMAGE, IMAGE_MIRROR)
# Both registries serve this exact manifest-list digest for the pinned tag
# (verified 2026-11-27). The mirror name is accepted only when the pulled image
# resolves to it, so a name/tag match alone is never enough.
IMAGE_DIGEST = "sha256:80d7b27c3e8d77cfa7226eee9508671796da214781ff15a35b3670d7ad5ee453"
URL = "postgresql://postgres:postgres@127.0.0.1:54322/postgres?sslmode=disable"
LOCK = Path("/tmp/convergeo-typegen-explicit-window.lock")
OWNERSHIP_MARKER = ".owned-typegen-stack"
ADOPTION = "20260929120003"
# The pinned CLI creates only these three columns. The six-column staging
# history is preserved and checked by the separate staging fixture workflow.
LEDGER_COLUMNS = "version,name,statements"
NATIVE_LEDGER_SCHEMA = [
    ["version", "text", True],
    ["statements", "text[]", False],
    ["name", "text", False],
]
SIX_COLUMN_FIXTURE_SCHEMA = [
    *NATIVE_LEDGER_SCHEMA,
    ["created_by", "text", False],
    ["idempotency_key", "text", False],
    ["rollback", "text[]", False],
]
STAGES = frozenset(
    {
        "entry",
        "source_inventory",
        "checkout_identity",
        "suffix_order",
        "cli_version",
        "scratch_directory",
        "stack_ownership",
        "network_binding",
        "prefix_copy",
        "cli_start",
        "container_identity",
        "prefix_reset",
        "prefix_ledger",
        "cli_reference_push",
        "cli_reference_check",
        "predecessor_reset",
        "predecessor_ledger",
        "suffix_replay",
        "final_ledger",
        "six_fixture_reset",
        "six_fixture_schema",
        "six_fixture_suffix",
        "six_fixture_ledger",
        "full_reset",
        "full_ledger",
    }
)
ERROR_CODES = frozenset(
    {
        "BOUNDARY_REJECTED",
        "CLI_REFERENCE_MISMATCH",
        "CLI_VERSION_MISMATCH",
        "COMMAND_FAILED",
        "COMMAND_UNAVAILABLE",
        "CONTAINER_MISMATCH",
        "CONTAINER_MISSING",
        "GUARD_REJECTED",
        "HISTORY_MISMATCH",
        "IMAGE_MISMATCH",
        "SOURCE_MISMATCH",
        "SQL_FAILED",
        "SQL_UNAVAILABLE",
        "UNEXPECTED_EXCEPTION",
        "VERSION_MISMATCH",
        "WORKDIR_UNAVAILABLE",
    }
)


class RehearsalError(RuntimeError):
    """A bounded disposable proof failed without exposing database contents."""

    def __init__(self, message: str, *, code: str = "GUARD_REJECTED") -> None:
        if code not in ERROR_CODES:
            raise ValueError("unreviewed disposable proof error code")
        super().__init__(message)
        self.code = code


@dataclass
class StageTracker:
    current: str = "entry"

    def enter(self, stage: str) -> None:
        if stage not in STAGES:
            raise ValueError("unreviewed disposable proof stage")
        self.current = stage
        print(f"proof_stage|{stage}|BEGIN", file=sys.stderr, flush=True)


def failure_marker(tracker: StageTracker, exc: Exception) -> str:
    """Emit only fixed labels; exception messages may contain database output."""
    stage = tracker.current if tracker.current in STAGES else "entry"
    if isinstance(exc, RehearsalError):
        code = exc.code
    elif isinstance(exc, BoundaryError):
        code = "BOUNDARY_REJECTED"
    elif isinstance(exc, OSError) and tracker.current in {
        "scratch_directory",
        "stack_ownership",
        "prefix_copy",
    }:
        code = "WORKDIR_UNAVAILABLE"
    else:
        code = "UNEXPECTED_EXCEPTION"
    if code not in ERROR_CODES:
        code = "UNEXPECTED_EXCEPTION"
    return f"error: bounded disposable proof failed: stage={stage} code={code}"


def checked(args: list[str], *, data: bytes | None = None, timeout: int = 600) -> bytes:
    try:
        result = subprocess.run(
            args, input=data, capture_output=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RehearsalError(
            f"disposable command unavailable: {Path(args[0]).name}",
            code="COMMAND_UNAVAILABLE",
        ) from exc
    if result.returncode:
        raise RehearsalError(
            f"disposable command failed: {Path(args[0]).name} ({result.returncode})",
            code="COMMAND_FAILED",
        )
    return result.stdout.strip()


def sql(container: str, query: str, *, expected_failure: bool = False) -> bytes:
    args = [
        "docker",
        "exec",
        "-i",
        container,
        "psql",
        "-U",
        "postgres",
        "-d",
        "postgres",
        "-X",
        "-q",
        "-A",
        "-t",
        "-v",
        "ON_ERROR_STOP=1",
    ]
    try:
        result = subprocess.run(
            args, input=query.encode(), capture_output=True, timeout=300, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RehearsalError(
            "disposable SQL command unavailable", code="SQL_UNAVAILABLE"
        ) from exc
    if expected_failure:
        if result.returncode == 0 or b"disposable history refusal" not in result.stderr:
            raise RehearsalError(
                "injected history refusal was not the observed failure"
            )
    elif result.returncode:
        raise RehearsalError(
            f"disposable SQL failed ({result.returncode})", code="SQL_FAILED"
        )
    return result.stdout.strip()


def cli(workdir: Path, *args: str) -> None:
    checked(["supabase", "--workdir", str(workdir), "db", *args], timeout=900)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def catalog_hash(container: str) -> str:
    """Hash the fixture's complete schema, including ACLs, without emitting it."""
    return digest(
        checked(
            [
                "docker",
                "exec",
                container,
                "pg_dump",
                "-U",
                "postgres",
                "-d",
                "postgres",
                "--schema-only",
                "--restrict-key=ConvergeoTypegenCatalog",
            ]
        )
    )


def assert_native_ledger_schema(container: str) -> None:
    """Require CLI columns without assuming defaults on an existing table.

    CLI 2.109.1 uses IF NOT EXISTS; our fixture INSERT explicitly sets all
    three native fields. No staging-only metadata is synthesized here.
    """
    raw = sql(
        container,
        """
SELECT coalesce(jsonb_agg(jsonb_build_array(
    attname, format_type(atttypid, atttypmod), attnotnull
) ORDER BY attnum), '[]'::jsonb)
FROM pg_attribute
WHERE attrelid = 'supabase_migrations.schema_migrations'::regclass
  AND attnum > 0 AND NOT attisdropped;
""",
    )
    try:
        actual = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise RehearsalError("malformed native ledger schema") from exc
    if actual != NATIVE_LEDGER_SCHEMA:
        raise RehearsalError(
            "pinned CLI migration table schema changed", code="HISTORY_MISMATCH"
        )


def ledger(container: str, versions: list[str] | None = None) -> list[list[object]]:
    predicate = (
        "true"
        if versions is None
        else "version IN (" + ",".join(f"'{v}'" for v in versions) + ")"
    )
    if versions is not None and any(
        re.fullmatch(r"[0-9]+", v) is None for v in versions
    ):
        raise RehearsalError("unreviewed migration version")
    raw = sql(
        container,
        f"""
SELECT coalesce(jsonb_agg(jsonb_build_array({LEDGER_COLUMNS}) ORDER BY version), '[]'::jsonb)
FROM supabase_migrations.schema_migrations WHERE {predicate};
""",
    )
    try:
        rows = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise RehearsalError("malformed disposable history") from exc
    if not isinstance(rows, list) or any(
        not isinstance(row, list) or len(row) != 3 for row in rows
    ):
        raise RehearsalError("unexpected disposable history shape")
    return rows


def install_six_column_fixture(container: str) -> None:
    """Add synthetic metadata only to this runner-owned CLI history table."""
    assert_native_ledger_schema(container)
    sql(
        container,
        """
ALTER TABLE supabase_migrations.schema_migrations
  ADD COLUMN created_by text,
  ADD COLUMN idempotency_key text UNIQUE,
  ADD COLUMN rollback text[];
WITH numbered AS (
  SELECT version, row_number() OVER (ORDER BY version) AS ordinal
  FROM supabase_migrations.schema_migrations
)
UPDATE supabase_migrations.schema_migrations AS m
SET created_by = CASE WHEN numbered.ordinal % 2 = 0 THEN 'synthetic-ci' ELSE NULL END,
    idempotency_key = 'synthetic-' || m.version,
    rollback = CASE numbered.ordinal
      WHEN 1 THEN NULL::text[]
      WHEN 2 THEN ARRAY[]::text[]
      WHEN 3 THEN '[-2:-2]={synthetic}'::text[]
      ELSE ARRAY['synthetic']::text[] END
FROM numbered WHERE m.version = numbered.version;
""",
    )


def six_fixture_rows(container: str) -> list[list[object]]:
    """Keep exact synthetic array bytes and bounds in memory, never in logs."""
    raw = sql(
        container,
        """
SELECT coalesce(jsonb_agg(jsonb_build_array(
  version, name, encode(array_send(statements), 'hex'), array_dims(statements),
  created_by, idempotency_key, encode(array_send(rollback), 'hex'), array_dims(rollback)
) ORDER BY version), '[]'::jsonb)
FROM supabase_migrations.schema_migrations;
""",
    )
    try:
        rows = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise RehearsalError("malformed synthetic six-column history") from exc
    if not isinstance(rows, list) or any(
        not isinstance(row, list) or len(row) != 8 for row in rows
    ):
        raise RehearsalError("unexpected synthetic six-column history shape")
    return rows


def assert_six_fixture_schema(container: str) -> None:
    raw = sql(
        container,
        """
SELECT coalesce(jsonb_agg(jsonb_build_array(
  attname, format_type(atttypid, atttypmod), attnotnull
) ORDER BY attnum), '[]'::jsonb)
FROM pg_attribute
WHERE attrelid = 'supabase_migrations.schema_migrations'::regclass
  AND attnum > 0 AND NOT attisdropped;
""",
    )
    try:
        actual = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise RehearsalError("malformed synthetic ledger schema") from exc
    if actual != SIX_COLUMN_FIXTURE_SCHEMA:
        raise RehearsalError("synthetic ledger schema changed", code="HISTORY_MISMATCH")
    keys = sql(
        container,
        """
SELECT jsonb_build_array(
  EXISTS (
    SELECT 1 FROM pg_constraint c JOIN pg_attribute a
      ON a.attrelid = c.conrelid AND a.attname = 'version'
    WHERE c.conrelid = 'supabase_migrations.schema_migrations'::regclass
      AND c.contype = 'p' AND c.conkey = ARRAY[a.attnum]::smallint[]
  ),
  EXISTS (
    SELECT 1 FROM pg_constraint c JOIN pg_attribute a
      ON a.attrelid = c.conrelid AND a.attname = 'idempotency_key'
    WHERE c.conrelid = 'supabase_migrations.schema_migrations'::regclass
      AND c.contype = 'u' AND c.conkey = ARRAY[a.attnum]::smallint[]
  )
);
""",
    )
    try:
        expected_keys = json.loads(keys)
    except (ValueError, TypeError) as exc:
        raise RehearsalError("malformed synthetic ledger keys") from exc
    if expected_keys != [True, True]:
        raise RehearsalError("synthetic ledger keys changed", code="HISTORY_MISMATCH")


def assert_six_fixture_preserved(
    before: list[list[object]],
    after: list[list[object]],
    versions: list[str],
    prefix: int,
) -> None:
    """Check old six-column rows exactly and new rows against fixture defaults."""
    if (
        prefix < 3
        or len(before) != prefix
        or len(after) != len(versions)
        or [row[0] for row in before] != versions[:prefix]
        or [row[0] for row in after] != versions
        or after[:prefix] != before
        or len({row[5] for row in before}) != prefix
        or any(row[5] != "synthetic-" + row[0] for row in before)
        or before[0][6] is not None
        or before[1][6] is None
        or before[1][7] is not None
        or before[2][7] != "[-2:-2]"
        or any(row[4:8] != [None, None, None, None] for row in after[prefix:])
    ):
        raise RehearsalError(
            "synthetic six-column history was not preserved", code="HISTORY_MISMATCH"
        )


def assert_native_reference_rows(
    actual: list[list[object]], expected: list[list[object]]
) -> None:
    """New six-column rows must also retain the CLI's truthful source SQL."""
    if actual != expected:
        raise RehearsalError(
            "six-column suffix differs from native CLI history",
            code="CLI_REFERENCE_MISMATCH",
        )


def require_pinned_digest(details: dict) -> None:
    """The ECR name is the pin; the ghcr mirror must resolve to the same digest."""
    image = details.get("Config", {}).get("Image")
    if image == IMAGE:
        return
    digests = json.loads(
        checked(
            [
                "docker",
                "image",
                "inspect",
                details["Image"],
                "--format",
                "{{json .RepoDigests}}",
            ]
        )
    )
    if image != IMAGE_MIRROR or not any(
        str(item).endswith("@" + IMAGE_DIGEST) for item in digests or []
    ):
        raise RehearsalError(
            "mirror image digest is not the pinned digest", code="IMAGE_MISMATCH"
        )


def target_container() -> str:
    matches = (
        checked(
            ["docker", "ps", "--filter", f"name=^/{CONTAINER}$", "--format", "{{.ID}}"]
        )
        .decode()
        .splitlines()
    )
    if len(matches) != 1 or not re.fullmatch(r"[0-9a-f]{12,64}", matches[0]):
        raise RehearsalError(
            "unique marked typegen container is missing", code="CONTAINER_MISSING"
        )
    container = matches[0]
    details = json.loads(
        checked(["docker", "inspect", container, "--format", "{{json .}}"])
    )
    ports = details["NetworkSettings"]["Ports"].get("5432/tcp")
    if details["Config"]["Image"] not in ACCEPTED_IMAGES:
        raise RehearsalError(
            f"typegen image changed: {details['Config']['Image']}",
            code="IMAGE_MISMATCH",
        )
    require_pinned_digest(details)
    if (
        details["Name"] != f"/{CONTAINER}"
        or not details["State"]["Running"]
        or ports != [{"HostIp": "127.0.0.1", "HostPort": "54322"}]
    ):
        raise RehearsalError(
            "typegen container identity or loopback binding changed",
            code="CONTAINER_MISMATCH",
        )
    if sql(container, "SHOW server_version_num;") != b"170006":
        raise RehearsalError(
            "qualified PostgreSQL patch changed", code="VERSION_MISMATCH"
        )
    return container


def network_details(network_id: str) -> dict:
    if re.fullmatch(r"[0-9a-f]{64}", network_id) is None:
        raise RehearsalError("invalid disposable network ID", code="CONTAINER_MISMATCH")
    details = json.loads(
        checked(["docker", "network", "inspect", network_id, "--format", "{{json .}}"])
    )
    if (
        details.get("Id") != network_id
        or details.get("Name") != NETWORK
        or details.get("Driver") != "bridge"
        or details.get("Labels", {}).get("com.supabase.cli.project") != PROJECT
        or details.get("Labels", {}).get(NETWORK_OWNER_LABEL) != "1"
    ):
        raise RehearsalError(
            "disposable network identity changed", code="CONTAINER_MISMATCH"
        )
    return details


def bind_disposable_network(state: WindowState) -> None:
    """Set the pinned CLI's otherwise unspecified host binding to loopback.

    CLI 2.109.1 publishes DB with HostPort only and reuses an existing named
    network. The bridge option affects its default host IP without changing
    the CLI image, database URL, or the strict post-start container guard.
    """
    if checked(
        [
            "docker",
            "network",
            "ls",
            "--filter",
            f"name=^{NETWORK}$",
            "--format",
            "{{.ID}}",
        ]
    ).strip():
        raise RehearsalError(
            "disposable network already exists", code="CONTAINER_MISMATCH"
        )
    network_id = checked(
        [
            "docker",
            "network",
            "create",
            "--driver",
            "bridge",
            "--opt",
            f"{NETWORK_BIND_OPTION}=127.0.0.1",
            "--label",
            f"com.supabase.cli.project={PROJECT}",
            "--label",
            f"{NETWORK_OWNER_LABEL}=1",
            NETWORK,
        ]
    ).decode()
    if re.fullmatch(r"[0-9a-f]{64}", network_id) is None:
        raise RehearsalError(
            "disposable network ID is invalid", code="CONTAINER_MISMATCH"
        )
    state.owned_network = network_id
    details = network_details(network_id)
    if (
        details.get("Options", {}).get(NETWORK_BIND_OPTION) != "127.0.0.1"
        or details.get("Containers") != {}
    ):
        raise RehearsalError(
            "disposable network is not loopback-only and empty",
            code="CONTAINER_MISMATCH",
        )


def started_container_on_network(network_id: str) -> str:
    """Identify the just-created CLI container before checking its port mapping."""
    matches = (
        checked(
            ["docker", "ps", "--filter", f"name=^/{CONTAINER}$", "--format", "{{.ID}}"]
        )
        .decode()
        .splitlines()
    )
    if len(matches) != 1 or re.fullmatch(r"[0-9a-f]{12,64}", matches[0]) is None:
        raise RehearsalError(
            "new disposable database is missing", code="CONTAINER_MISSING"
        )
    details = json.loads(
        checked(["docker", "inspect", matches[0], "--format", "{{json .}}"])
    )
    network = details.get("NetworkSettings", {}).get("Networks", {}).get(NETWORK, {})
    if details.get("Config", {}).get("Image") not in ACCEPTED_IMAGES:
        raise RehearsalError(
            f"new disposable image changed: {details.get('Config', {}).get('Image')}",
            code="IMAGE_MISMATCH",
        )
    require_pinned_digest(details)
    if (
        not details.get("Id", "").startswith(matches[0])
        or details.get("Name") != f"/{CONTAINER}"
        or details.get("Config", {}).get("Labels", {}).get("com.supabase.cli.project")
        != PROJECT
        or not details.get("State", {}).get("Running")
        or network.get("NetworkID") != network_id
    ):
        raise RehearsalError(
            "new disposable database ownership changed", code="CONTAINER_MISMATCH"
        )
    return matches[0]


def source_inventory(workdir: Path) -> tuple[list[Path], int]:
    config = workdir / "supabase/config.toml"
    try:
        with config.open("rb") as handle:
            parsed = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise RehearsalError(
            "disposable profile config is unavailable or malformed",
            code="SOURCE_MISMATCH",
        ) from exc
    db = parsed.get("db")
    seed = db.get("seed") if isinstance(db, dict) else None
    if (
        parsed.get("project_id") != PROJECT
        or not isinstance(db, dict)
        or db.get("major_version") != 17
        or not isinstance(seed, dict)
        or seed.get("enabled") is not False
        or db.get("port") != 54322
    ):
        raise RehearsalError(
            "workdir is not the reviewed disposable profile", code="SOURCE_MISMATCH"
        )
    files = sorted((workdir / "supabase/migrations").glob("*.sql"))
    committed = sorted((ROOT / "supabase/migrations").glob("*.sql"))
    if len(files) != 248 or [p.name for p in files] != [p.name for p in committed]:
        raise RehearsalError(
            "disposable copy does not match 248 source migrations",
            code="SOURCE_MISMATCH",
        )
    for source, copy in zip(committed, files, strict=True):
        try:
            matches = digest(source.read_bytes()) == digest(copy.read_bytes())
        except OSError as exc:
            raise RehearsalError(
                "disposable migration source is unreadable", code="SOURCE_MISMATCH"
            ) from exc
        if not matches:
            raise RehearsalError(
                "disposable migration copy changed", code="SOURCE_MISMATCH"
            )
    if not any(p.name.startswith(ADOPTION + "_") for p in files):
        raise RehearsalError(
            "service adoption predecessor is missing", code="SOURCE_MISMATCH"
        )
    for name in BOUND_FILES:
        parse_bound_file(name)
    if FIRST not in [p.name for p in files]:
        raise RehearsalError(
            "reviewed migration boundary is missing", code="SOURCE_MISMATCH"
        )
    return files, [p.name for p in files].index(FIRST)


@contextmanager
def visible_prefix(files: list[Path], through: int, holding: Path) -> Iterator[None]:
    """Hide only temporary copies after through; restore even on failure."""
    hidden = files[through + 1 :]
    moved: list[Path] = []
    try:
        for path in hidden:
            os.replace(path, holding / path.name)
            moved.append(path)
        yield
    finally:
        for path in moved:
            os.replace(holding / path.name, path)


@dataclass
class WindowState:
    owned_network: str | None = None
    owned_container: str | None = None


def mark_owned(workdir: Path, state: WindowState, container: str) -> None:
    if re.fullmatch(r"[0-9a-f]{12,64}", container) is None:
        raise RehearsalError("invalid owned container ID")
    state.owned_container = container
    (workdir / OWNERSHIP_MARKER).write_text(container + "\n", encoding="ascii")


@contextmanager
def owned_window(workdir: Path, files: list[Path]) -> Iterator[WindowState]:
    """Hold the fixed lock through any cleanup of the stack this run started."""
    with LOCK.open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if checked(
            ["docker", "ps", "--filter", f"name=^/{CONTAINER}$", "--format", "{{.ID}}"]
        ).strip():
            raise RehearsalError(
                "typegen stack must be newly created by this proof",
                code="CONTAINER_MISMATCH",
            )
        state = WindowState()
        try:
            yield state
        except BaseException:
            if state.owned_container is not None:
                try:
                    verified, _ = source_inventory(workdir)
                    if verified != files or target_container() != state.owned_container:
                        raise RehearsalError("owned disposable target changed")
                    cli(workdir, "reset", "--no-seed")
                    restored_container = target_container()
                    mark_owned(workdir, state, restored_container)
                    if len(ledger(restored_container)) != len(files):
                        raise RehearsalError(
                            "failure cleanup did not restore full history"
                        )
                    print("failure_cleanup|restored_207|PASS")
                except Exception:
                    print(
                        "error: disposable failure cleanup could not restore 248 migrations",
                        file=sys.stderr,
                    )
            elif state.owned_network is not None:
                try:
                    matches = (
                        checked(
                            [
                                "docker",
                                "network",
                                "ls",
                                "--filter",
                                f"name=^{NETWORK}$",
                                "--format",
                                "{{.ID}}",
                            ]
                        )
                        .decode()
                        .splitlines()
                    )
                    if matches:
                        if len(matches) != 1 or not state.owned_network.startswith(
                            matches[0]
                        ):
                            raise RehearsalError("owned network ID changed")
                        details = network_details(state.owned_network)
                        if details.get("Containers") != {}:
                            raise RehearsalError("owned network is not empty")
                        checked(["docker", "network", "rm", state.owned_network])
                except Exception:
                    print(
                        "error: owned disposable network could not be removed",
                        file=sys.stderr,
                    )
            raise


def assert_prefix(container: str, expected: list[list[object]], count: int) -> None:
    current = ledger(container)
    if len(current) < count or current[:count] != expected[:count]:
        raise RehearsalError(
            "predecessor migration history changed", code="HISTORY_MISMATCH"
        )


def batch_end(files: list[Path], start: int) -> int:
    """Index of the last file in the consecutive non-BOUND run from start."""
    end = start
    while end + 1 < len(files) and files[end + 1].name not in BOUND_FILES:
        end += 1
    return end


def assert_batch_ledger(current: list[list[object]], files: list[Path], end: int) -> None:
    if [row[0] for row in current] != [p.stem.split("_", 1)[0] for p in files[: end + 1]]:
        raise RehearsalError("intervening CLI migration order changed")


def rejection_trigger(container: str, version: str, *, create: bool) -> None:
    if re.fullmatch(r"[0-9]+", version) is None:
        raise RehearsalError("unreviewed trigger version")
    if create:
        sql(
            container,
            f"""
CREATE FUNCTION supabase_migrations.reject_explicit_fixture() RETURNS trigger
LANGUAGE plpgsql AS $$ BEGIN
  IF NEW.version = '{version}' THEN RAISE EXCEPTION 'disposable history refusal'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER reject_explicit_fixture BEFORE INSERT
ON supabase_migrations.schema_migrations FOR EACH ROW
EXECUTE FUNCTION supabase_migrations.reject_explicit_fixture();
""",
        )
    else:
        sql(
            container,
            """
DROP TRIGGER reject_explicit_fixture ON supabase_migrations.schema_migrations;
DROP FUNCTION supabase_migrations.reject_explicit_fixture();
""",
        )


def commit_without_ack(container: str, version: str, body: bytes) -> None:
    """Observe committed fixture history, then cut the psql acknowledgement."""
    args = [
        "docker",
        "exec",
        "-i",
        container,
        "psql",
        "-U",
        "postgres",
        "-d",
        "postgres",
        "-X",
        "-q",
        "-A",
        "-t",
        "-v",
        "ON_ERROR_STOP=1",
    ]
    with TemporaryFile() as payload:
        payload.write(body + b"\nSELECT pg_sleep(30);\n")
        payload.seek(0)
        process = subprocess.Popen(
            args,
            stdin=payload,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                if len(ledger(container, [version])) == 1:
                    if process.poll() is not None:
                        raise RehearsalError(
                            "fixture client finished before acknowledgement was cut"
                        )
                    # SIGKILL, not SIGTERM: newer runner docker CLIs exit 0 on
                    # SIGTERM, which falsely reads as an acknowledged commit.
                    process.kill()
                    process.wait(timeout=5)
                    if process.returncode == 0:
                        raise RehearsalError(
                            "fixture client did not lose acknowledgement"
                        )
                    return
                if process.poll() is not None:
                    raise RehearsalError("fixture body failed before committed history")
                time.sleep(0.1)
            raise RehearsalError("timed out waiting for committed fixture history")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)


def check_cli_reference(
    container: str, files: list[Path], first_index: int
) -> list[list[object]]:
    rows = ledger(container)
    expected_versions = [path.stem.split("_", 1)[0] for path in files]
    if [row[0] for row in rows] != expected_versions:
        raise RehearsalError(
            "pinned CLI did not apply the complete source suffix",
            code="CLI_REFERENCE_MISMATCH",
        )
    for filename in BOUND_FILES:
        boundary = parse_bound_file(filename)
        matches = [row for row in rows if row[0] == boundary.version]
        if matches != [expected_history_row(boundary)]:
            raise RehearsalError(
                f"pinned CLI native history differs for {filename}",
                code="CLI_REFERENCE_MISMATCH",
            )
    print(f"cli_statement_serialization|PASS|{len(BOUND_FILES)}")
    return rows[:first_index]


def expected_history_row(boundary: Boundary) -> list[object]:
    row = list(boundary.native_history_row())
    row[2] = list(row[2])
    return row


def run(workdir: Path, tracker: StageTracker | None = None) -> None:
    tracker = tracker or StageTracker()
    tracker.enter("source_inventory")
    files, first_index = source_inventory(workdir)
    tracker.enter("checkout_identity")
    source = checked(["git", "-C", str(ROOT), "rev-parse", "HEAD"]).decode()
    tree = checked(["git", "-C", str(ROOT), "rev-parse", "HEAD^{tree}"]).decode()
    if (
        re.fullmatch(r"[0-9a-f]{40}", source) is None
        or re.fullmatch(r"[0-9a-f]{40}", tree) is None
        or (
            os.environ.get("QUALIFICATION_SHA")
            and os.environ["QUALIFICATION_SHA"] != source
        )
    ):
        raise RehearsalError(
            "qualified checkout identity changed", code="SOURCE_MISMATCH"
        )
    tracker.enter("suffix_order")
    names = [path.name for path in files]
    if LAST not in names or names[names.index(LAST) + 1 :] != list(REVIEWED_SUFFIX):
        raise RehearsalError("reviewed suffix order changed", code="SOURCE_MISMATCH")
    tracker.enter("cli_version")
    if checked(["supabase", "--version"]).decode().splitlines()[0] != "2.109.1":
        raise RehearsalError("pinned Supabase CLI changed", code="CLI_VERSION_MISMATCH")
    tracker.enter("scratch_directory")
    with TemporaryDirectory(prefix="typegen-explicit-", dir=workdir) as scratch:
        holding = Path(scratch)
        tracker.enter("stack_ownership")
        with owned_window(workdir, files) as window:
            tracker.enter("network_binding")
            bind_disposable_network(window)
            tracker.enter("prefix_copy")
            with visible_prefix(files, first_index - 1, holding):
                tracker.enter("cli_start")
                cli(workdir, "start")
                tracker.enter("container_identity")
                if window.owned_network is None:
                    raise RehearsalError("disposable network ownership is missing")
                mark_owned(
                    workdir,
                    window,
                    started_container_on_network(window.owned_network),
                )
                container = target_container()
                if container != window.owned_container:
                    raise RehearsalError("new disposable database ID changed")
                tracker.enter("prefix_reset")
                cli(workdir, "reset", "--no-seed")
                tracker.enter("container_identity")
                container = target_container()
                mark_owned(workdir, window, container)
                tracker.enter("prefix_ledger")
                assert_native_ledger_schema(container)
                prefix = ledger(container)
                expected_prefix = [
                    path.stem.split("_", 1)[0] for path in files[:first_index]
                ]
                if [
                    row[0] for row in prefix
                ] != expected_prefix or ADOPTION not in expected_prefix:
                    raise RehearsalError(
                        "predecessor ledger is incomplete", code="HISTORY_MISMATCH"
                    )
            # Native pinned CLI execution establishes the statement arrays.
            tracker.enter("cli_reference_push")
            cli(workdir, "push", "--db-url", URL, "--include-all", "--yes")
            tracker.enter("cli_reference_check")
            baseline = check_cli_reference(container, files, first_index)
            # Recreate the exact predecessor state. Never test on the final schema.
            tracker.enter("predecessor_reset")
            with visible_prefix(files, first_index - 1, holding):
                cli(workdir, "reset", "--no-seed")
                tracker.enter("container_identity")
                container = target_container()
                mark_owned(workdir, window, container)
                tracker.enter("predecessor_ledger")
                assert_native_ledger_schema(container)
                assert_prefix(container, baseline, first_index)
                if len(ledger(container)) != first_index:
                    raise RehearsalError(
                        "predecessor reset retained suffix history",
                        code="HISTORY_MISMATCH",
                    )
            completed: list[list[object]] = []
            batched_through = first_index - 1
            for index in range(first_index, len(files)):
                if index <= batched_through:
                    continue
                tracker.enter("suffix_replay")
                path = files[index]
                before = ledger(container)
                if [row[0] for row in before] != [
                    prior.stem.split("_", 1)[0] for prior in files[:index]
                ]:
                    raise RehearsalError(
                        "unexpected migration history before body",
                        code="HISTORY_MISMATCH",
                    )
                assert_prefix(container, baseline, first_index)
                if path.name in BOUND_FILES:
                    boundary = parse_bound_file(path.name)
                    if path.read_bytes() != boundary.raw:
                        raise RehearsalError(
                            "original body copy changed", code="SOURCE_MISMATCH"
                        )
                    rejection_trigger(container, boundary.version, create=True)
                    before_catalog = catalog_hash(container)
                    sql(
                        container,
                        boundary.with_disposable_history_before_commit().decode(),
                        expected_failure=True,
                    )
                    after_catalog = catalog_hash(container)
                    if before_catalog != after_catalog or ledger(container) != before:
                        raise RehearsalError(
                            "original body or history escaped failed transaction"
                        )
                    rejection_trigger(container, boundary.version, create=False)
                    # Cut the client's acknowledgement after commit, then
                    # establish the exact row before attempting any retry.
                    commit_without_ack(
                        container,
                        boundary.version,
                        boundary.with_disposable_history_before_commit(),
                    )
                    current = ledger(container, [boundary.version])
                    expected_row = expected_history_row(boundary)
                    if current != [expected_row]:
                        raise RehearsalError(
                            "successful body has an untruthful native CLI ledger"
                        )
                    completed.append(current[0])
                    verify_disposable_prefix(completed)
                    with visible_prefix(files, index, holding):
                        stable = catalog_hash(container)
                        cli(workdir, "push", "--db-url", URL, "--include-all", "--yes")
                        if (
                            catalog_hash(container) != stable
                            or ledger(container) != before + current
                        ):
                            raise RehearsalError(
                                "lost-ack resume changed a committed migration"
                            )
                    print(
                        f"original_body_atomicity|{boundary.version}|PASS|{before_catalog}|{after_catalog}"
                    )
                else:
                    # One push applies the whole consecutive run of non-BOUND
                    # migrations in order; the ledger guard is unchanged.
                    end = batch_end(files, index)
                    with visible_prefix(files, end, holding):
                        cli(workdir, "push", "--db-url", URL, "--include-all", "--yes")
                    assert_prefix(container, baseline, first_index)
                    assert_batch_ledger(ledger(container), files, end)
                    batched_through = end
            tracker.enter("final_ledger")
            if len(ledger(container)) != len(files):
                raise RehearsalError(
                    "original-body rehearsal did not finish the source suffix"
                )
            assert_prefix(container, baseline, first_index)
            native_reference = ledger(container)
            # The native CLI proof above does not exercise the six-column
            # staging history shape. Replay only the eight-file suffix again
            # against synthetic metadata; no hosted history values enter CI.
            tracker.enter("six_fixture_reset")
            with visible_prefix(files, first_index - 1, holding):
                cli(workdir, "reset", "--no-seed")
                tracker.enter("container_identity")
                container = target_container()
                mark_owned(workdir, window, container)
                assert_native_ledger_schema(container)
                assert_prefix(container, baseline, first_index)
            tracker.enter("six_fixture_schema")
            install_six_column_fixture(container)
            assert_six_fixture_schema(container)
            six_before = six_fixture_rows(container)
            tracker.enter("six_fixture_suffix")
            cli(workdir, "push", "--db-url", URL, "--include-all", "--yes")
            tracker.enter("six_fixture_ledger")
            assert_six_fixture_schema(container)
            assert_native_reference_rows(ledger(container), native_reference)
            assert_six_fixture_preserved(
                six_before,
                six_fixture_rows(container),
                [path.stem.split("_", 1)[0] for path in files],
                first_index,
            )
            print(
                f"synthetic_six_column_suffix|PASS|{first_index}|{len(files) - first_index}"
            )
            # Restore the job's ordinary qualified profile for typegen and ACLs.
            tracker.enter("full_reset")
            cli(workdir, "reset", "--no-seed")
            tracker.enter("container_identity")
            container = target_container()
            mark_owned(workdir, window, container)
            tracker.enter("full_ledger")
            assert_native_ledger_schema(container)
            if len(ledger(container)) != len(files):
                raise RehearsalError(
                    "normal full replay did not restore 248 migrations"
                )
            print(f"qualified_source|{source}|{tree}")
            print("qualified_original_body_replay|PASS|5")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(
            "usage: rehearse_explicit_transaction_profile.py DISPOSABLE_WORKDIR"
        )
    workdir = Path(sys.argv[1]).resolve()
    tracker = StageTracker()
    try:
        run(workdir, tracker)
    except Exception as exc:
        print(failure_marker(tracker, exc), file=sys.stderr)
        raise SystemExit(1) from exc
