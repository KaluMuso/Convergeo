"""Repository-only controls for the schema convergence release contract."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
MODULE_PATH = REPO_ROOT / "scripts" / "ci" / "schema_convergence.py"
COHORTS_PATH = REPO_ROOT / "scripts" / "ci" / "schema-convergence-cohorts.json"
EQUIVALENCE_PATH = REPO_ROOT / "scripts/ci/staging-migration-equivalence.json"
PHYSICAL_MANIFEST_PATH = REPO_ROOT / "scripts/ci/staging-physical-parity-manifest.json"
PHYSICAL_LIVE = REPO_ROOT / "scripts/ci/fixtures/sandbox-physical-state-live-20260814.json"
PHYSICAL_POST_CANONICAL = (
    REPO_ROOT / "scripts/ci/fixtures/sandbox-physical-state-post-canonical-push-20260814.json"
)
PHYSICAL_PRE_PARITY = (
    REPO_ROOT / "scripts/ci/fixtures/repository-replay-physical-state-pre-parity-20260814.json"
)
REHEARSAL_SCRIPT = REPO_ROOT / "scripts" / "ci" / "rehearse-schema-convergence.sh"
PREFLIGHT_SCRIPT = REPO_ROOT / "scripts/ci/preflight-staging-schema-convergence.sh"
DEPLOY_STAGING_WORKFLOW = REPO_ROOT / ".github/workflows/deploy-staging.yml"
PRODUCTION_DEPLOY_WORKFLOW = REPO_ROOT / ".github/workflows/deploy-production.yml"
LIVE_LEDGER = REPO_ROOT / "scripts/ci/fixtures/sandbox-live-ledger-20260813.txt"
POST_REPAIR_LEDGER = REPO_ROOT / "scripts/ci/fixtures/sandbox-post-repair-ledger-20260813.txt"

# Expected pending suffix relative to the immutable 2026-08-13 fixture.  This is
# deliberately test-owned data rather than output derived from the evaluator.
POST_REPAIR_PENDING_VERSIONS = [
    "20260812090000",
    "20260813064106",
    "20260813150000",
    "20260813160000",
    "20260813160100",
    "20260813160200",
    "20260815194500",
    "20260815230000",
    "20260816220000",
    "20260817200000",
    "20260827020000",
    "20260829120000",
    "20260831050000",
    "20260831051000",
    "20260921155234",
    "20260923010000",
    "20260923192645",
    "20260923193047",
    "20260923234129",
    "20260923234132",
    "20260924001011",
    "20260924015610",
    "20260924071905",
    "20260924095638",
    "20260924120417",
    "20260924120418",
    "20260924120419",
    # Published F1/F2 schema remains pending in the immutable historical ledger.
    "20260929120000",
    "20260929120001",
    "20260929120002",
    "20260929120003",
    "20260930170000",
    "20260930170100",
    "20260930203000",
    "20260930203100",
    # Additive merchant review corrections remain pending in this historical capture.
    "20261001120000",
    "20261001120100",
    "20261001120200",
    "20261006160000",
    "20261009100000",
    "20261009110000",
    "20261009124801",
    "20261011120000",
    "20261107120000",
    "20261107130000",
    "20261107140000",
    "20261107150000",
    "20261107160000",
    # 2026-11 queued features (additive): #766 home feed/ads + retention,
    # #765 vendor brand theme, #768 courier dispatch, #767 Ask daily quotas.
    "20261108100000",
    "20261108110000",
    "20261108120000",
    "20261109100000",
    "20261109120000",
    # #777 pilot fixes (additive): Band B fallback, fulfilment choices, cancel stock release.
    "20261113060000",
    "20261113070000",
    "20261113071000",
    # Pilot money/dispatch fixes: delivery_revenue ledger account kind + seed (additive).
    "20261113120500",
    # In-app notification center (additive, reversible).
    "20261113130000",
    # Rate-limit scope re-sync: notification/checkout-group scopes (additive, reversible).
    # Rate-limit scope constraint re-sync: notification/checkout-group scopes (additive).
    "20261114050000",
    # Listing fulfilment options + Class D may be sold new (additive, reversible).
    "20261115090000",
    # W8 bundles & offers (additive, reversible).
    "20261115120000",
    # Events collaboration: requests, audit, splits, organiser opt-in (additive, reversible).
    "20261115130000",
    # Events collaboration rate-limit scopes (additive, reversible).
    "20261115130100",
    # Analytics/RBAC audit S1: admin read-only on money tables (additive).
    "20261115140000",
    # Admin governance: D1 admin writes read-only; permissions, audit, consent (additive).
    "20261115140100",
    "20261115140200",
    # Analytics v2 (Intelligence 1A/1B), additive and flag-gated.
    "20261115150000",
    "20261115150100",
    "20261115150200",
    "20261115150300",
    "20261115150400",
    "20261115150500",
    "20261115150600",
    # Pay at the door: door payment tables + suspense account (additive, flag off).
    "20261115200000",
    # Event ticket integrity: ticket validity, promo limit, advance receivable.
    "20261115210000",
    # Business Home: offers + section flags, default off (additive, reversible).
    "20261115235500",
    "20261115235600",
    # Unified cart slice 1: event tickets in the cart + order lanes (additive, reversible).
    "20261116090000",
    # Coupons, gift orders, birthday greetings (additive; flags default off).
    "20261116100000",
    # Coupons: collection net of the coupon + coupon_funding leg (additive).
    "20261116100100",
    # Vendor listing plans (additive, reversible).
    "20261116110000",
    # Shared canonical photos + sha256 dedup (additive, reversible).
    "20261116110100",
    # Free events + free services: RSVP anchor, free bookings, money guards (additive, reversible).
    "20261116130000",
    # Multi-branch businesses: business -> shops, branch review, anti-dup (additive, flag off).
    "20261117000000",
    # Unpaid-order auto-cancel window config row (additive, reversible).
    "20261117010000",
    # Convergeo Points ledger + weekly seller digest, default off (additive, reversible).
    "20261117010100",
    "20261117010200",
    # In-app rows for never-silent lifecycle templates (additive, reversible).
    "20261117010300",
    # Plan limits on active listings, trials, paid extras (additive, reversible).
    "20261117020000",
    # Logistics phase 1: dispatch attempts/returns/custody, delivery funding, permissions;
    # intercity reference rate cards (additive).
    "20261122100000",
    "20261122100100",
    # Area-pair delivery pricing schema + Lusaka area seed (additive).
    "20261122100200",
    "20261122100300",
    # Web Push delivery queue + enqueue trigger (additive, reversible).
    "20261123090000",
    # Admin catalog control holds + typed ad targets (additive, documented down).
    "20261123100000",
    # Clips pilot allowlist + service packages (additive).
    "20261124090000",
    "20261124090100",
    # T8 social contacts, requests, blocks and 1:1 chat (additive, documented down).
    "20261124120000",
    # Ask Vergeo service-role checks use auth.role() (rewrite in place, no down).
    "20261126190000",
    # Ask Vergeo answer log + auditor findings (additive tables, trigger-based admin alert).
    "20261127090000",
    # Vendor sourcing hub (additive, documented down).
    "20261127100000",
    # Service packages become an open ordered list, cap 10 (additive, documented down).
    "20261127120000",
    # Admin-controlled catalog taxonomy (additive, documented down).
    "20261127130000",
    # Event archetype templates: events.archetype + archetype_details (additive, documented down).
    "20261127150000",
    # Lock vendor payout columns + client dispute/return inserts (additive).
    "20261128000000",
    # Service archetypes + validated attribute blobs (additive, documented down).
    "20261128090000",
    # Seed archetype service verticals into the admin-controlled taxonomy (additive, idempotent).
    "20261128100000",
    # Vendor free-delivery terms + minimum order + audit triggers (additive, atomic).
    "20261128120000",
    # Admin category presentation (additive, documented down).
    "20261128190000",
    # Vendor mobile app: push device tokens + per-vendor barcode (additive, documented down).
    "20261129090000",
    # Vendor bulk price edit: audit tables + atomic apply function (additive, documented down).
    "20261129100000",
    # One-time scrub of plaintext pickup PINs/QR tokens in the outbox (data-only, irreversible).
    "20261129110000",
    # S12: revoke client EXECUTE on 2 definer helpers + pin search_path (additive, documented down).
    "20261129180000",
    # Pilot: services/events 'coming soon' flags, default OFF (additive, documented down).
    "20261129200000",
    # Reauth + API rate-limit scopes registered in the manifest (additive, documented down).
    "20261201130000",
    # QA1-005: block owner writes to profiles.phone (additive, documented down).
    "20261201140000",
    # QA1-005: pilot contact phone on checkout_groups + flag, OFF (additive, documented down).
    "20261201150000",
    # Bundle booking guard: SQL row-lock write + booking filter (additive, documented down).
    "20261205100000",
    # Admin category AI assist: flag OFF, cost log, spend guard (additive, documented down).
    "20261205110000",
    # Service/event slug-keyed category presentations (additive, documented down).
    "20261205120000",
    # Revoke browser-role writes on audit/role tables (#1196; documented down).
    "20261206040000",
    # RLS helper functions moved to private schema; public RPC closed (additive, documented down).
    "20261206050000",
    # Listing AI assist: text budget, vendor quota, suggestion audit (additive).
    "20261206130000",
    # Review submit: service-role insert passes trigger (additive, documented down).
    "20261206140000",
    "20261210000000",
    # Founding-vendor offer: per-vendor commission override (additive, documented down).
    "20261211150000",
    # WhatsApp opt-in timestamp on profiles (additive, documented down).
    "20261212000000",
    # Shop sticker QR flag row (additive, documented down).
    "20261212010000",
    "20261212020000",
    "20261212030000",
    # COD typed-phone pilot flag (additive, documented down).
    "20261212170000",
    # Trial clock starts at shop approval (additive, documented down).
    "20261212180000",
    "20261212190000",
    # Product Q&A questions start pending (additive, documented down).
    "20261214180000",
    "20261214200000",
    "20261219200000",
    "20261220120000",
    # WhatsApp sign-in code send limit (additive, documented down).
    "20261221220000",
    "20261222161000",
    "20261222170000",
    "20261222172000",
    "20261222173000",
    "20261222175000",
    "20261222180000",
    "20261223220000",
    "20261223221000",
    # Browser read columns for review and activity (additive, documented down).
    "20261225100000",
    # Browser access follows the apps (additive, documented down).
    "20261225110000",
]


def _module() -> Any:
    spec = importlib.util.spec_from_file_location("schema_convergence", MODULE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


schema: Any = _module()


def _repo_versions() -> list[str]:
    migrations = schema.repository_migrations(REPO_ROOT / "supabase" / "migrations")
    return [migration.version for migration in migrations]


def _manifest() -> dict[str, Any]:
    loaded = json.loads(COHORTS_PATH.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def test_v1_profile_is_d33_d34_exact_and_blocks_future_activation() -> None:
    manifest = _manifest()
    schema.assert_v1_profile(manifest)
    profile = manifest["v1_release_profile"]
    assert profile["allowed_product_classes"] == ["A"]
    assert profile["allowed_conditions"] == ["new", "refurbished"]
    assert profile["allowed_sale_units"] == ["each"]
    assert profile["allowed_admin_roles"] == ["admin"]
    assert set(profile["blocked_roles"]) == {"superadmin", "moderator"}


def test_repository_migrations_have_unique_versions_and_manifest_is_deterministic() -> None:
    migrations = schema.repository_migrations(REPO_ROOT / "supabase" / "migrations")
    assert len(migrations) == len({migration.version for migration in migrations})
    # Bind the expected repair union to actual canonical SQL files.
    sql_files = sorted((REPO_ROOT / "supabase/migrations").glob("*.sql"))
    actual_versions = [path.name.split("_", 1)[0] for path in sql_files]
    assert len(sql_files) == len(migrations) == 248
    assert [migration.version for migration in migrations] == actual_versions
    repairs = ["20261009100000", "20261009110000", "20261009124801", "20261011120000"]
    # Reviewed #762 variants and #759-into-#718 money reconciliation replay after repairs,
    # then the 2026-11 queued features (#764-#768) and #777 pilot fixes in filename order.
    post_repair = [
        "20261107120000",
        "20261107130000",
        "20261107140000",
        "20261107150000",
        "20261107160000",
    ]
    queued_features = [
        "20261108100000",
        "20261108110000",
        "20261108120000",
        "20261109100000",
        "20261109120000",
    ]
    pilot_fixes = ["20261113060000", "20261113070000", "20261113071000"]
    money_dispatch = ["20261113120500"]
    notification_center = ["20261113130000"]
    rate_scope_sync = ["20261114050000"]
    listing_fulfilment = ["20261115090000"]
    bundles_offers = ["20261115120000"]
    events_collaboration = ["20261115130000", "20261115130100"]
    audit_s1 = ["20261115140000"]
    governance = ["20261115140100", "20261115140200"]
    analytics_v2 = [
        "20261115150000",
        "20261115150100",
        "20261115150200",
        "20261115150300",
        "20261115150400",
        "20261115150500",
        "20261115150600",
    ]
    pay_at_door = ["20261115200000"]
    event_integrity = ["20261115210000"]
    business_home = ["20261115235500", "20261115235600"]
    unified_cart = ["20261116090000"]
    coupons_gifts = ["20261116100000", "20261116100100"]
    capacity_plans_photos = ["20261116110000", "20261116110100"]
    free_events_services = ["20261116130000"]
    multi_branch = ["20261117000000"]
    unpaid_cancel = ["20261117010000"]
    points_digest = ["20261117010100", "20261117010200"]
    never_silent = ["20261117010300"]
    plan_limits = ["20261117020000"]
    catalog_control = ["20261123100000"]
    clips_packages = ["20261124090000", "20261124090100"]
    social_contacts = ["20261124120000"]
    ask_auth_role = ["20261126190000"]
    ask_answer_log = ["20261127090000"]
    sourcing_hub = ["20261127100000"]
    packages_open_list = ["20261127120000"]
    catalog_taxonomy = ["20261127130000"]
    event_archetypes = ["20261127150000"]
    lock_vendor_payout = ["20261128000000"]
    service_archetypes = ["20261128090000"]
    archetype_seed = ["20261128100000"]
    vendor_delivery_audit = ["20261128120000"]
    category_presentation = ["20261128190000"]
    vendor_devices_barcode = ["20261129090000"]
    vendor_price_change_batches = ["20261129100000"]
    pickup_pin_scrub = ["20261129110000"]
    s12_function_hardening = ["20261129180000"]
    pilot_flags = ["20261129200000"]
    reauth_rate_scopes = ["20261201130000"]
    profile_phone_guard = ["20261201140000"]
    checkout_contact_phone = ["20261201150000"]
    bundle_offer_guarded_write = ["20261205100000"]
    admin_category_ai = ["20261205110000"]
    taxonomy_slug_presentations = ["20261205120000"]
    revoke_client_audit_writes = ["20261206040000"]
    rls_helpers_private = ["20261206050000"]
    ai_assist_text_budget = ["20261206130000"]
    reviews_service_role_insert = ["20261206140000"]
    vendor_tpin_smart_invoice = ["20261210000000"]
    vendor_commission_overrides = ["20261211150000"]
    whatsapp_opt_in_timestamp = ["20261212000000"]
    shop_sticker_flag = ["20261212010000"]
    drop_rb_a4_merge = ["20261212020000"]
    lock_vendor_private_columns = ["20261212030000"]
    cod_unverified_contact_phone = ["20261212170000"]
    trial_starts_at_approval = ["20261212180000"]
    lock_vendor_location_phone = ["20261212190000"]
    product_questions_pending = ["20261214180000"]
    pilot_hide = ["20261214200000"]
    business_archetypes_more = ["20261219200000"]
    wholesale_buyer = ["20261220120000"]
    whatsapp_otp_send_limit = ["20261221220000"]
    wa_safeguards = ["20261222161000"]
    whatsapp_inbound = ["20261222170000"]
    private_artifacts = ["20261222172000"]
    cod_phone_confirm = ["20261222173000"]
    backup_reader = ["20261222175000"]
    tpin_unique = ["20261222180000"]
    marketing_email_evidence = ["20261223220000"]
    qa_flags = ["20261223221000"]
    browser_read_columns_for_review_and_activity = ["20261225100000"]
    browser_access_follows_the_apps = ["20261225110000"]
    logistics = ["20261122100000", "20261122100100"]
    area_pricing = ["20261122100200", "20261122100300"]
    web_push = ["20261123090000"]
    assert actual_versions[-109:] == (
        repairs
        + post_repair
        + queued_features
        + pilot_fixes
        + money_dispatch
        + notification_center
        + rate_scope_sync
        + listing_fulfilment
        + bundles_offers
        + events_collaboration
        + audit_s1
        + governance
        + analytics_v2
        + pay_at_door
        + event_integrity
        + business_home
        + unified_cart
        + coupons_gifts
        + capacity_plans_photos
        + free_events_services
        + multi_branch
        + unpaid_cancel
        + points_digest
        + never_silent
        + plan_limits
        + logistics
        + area_pricing
        + web_push
        + catalog_control
        + clips_packages
        + social_contacts
        + ask_auth_role
        + ask_answer_log
        + sourcing_hub
        + packages_open_list
        + catalog_taxonomy
        + event_archetypes
        + lock_vendor_payout
        + service_archetypes
        + archetype_seed
        + vendor_delivery_audit
        + category_presentation
        + vendor_devices_barcode
        + vendor_price_change_batches
        + pickup_pin_scrub
        + s12_function_hardening
        + pilot_flags
        + reauth_rate_scopes
        + profile_phone_guard
        + checkout_contact_phone
        + bundle_offer_guarded_write
        + admin_category_ai
        + taxonomy_slug_presentations
        + revoke_client_audit_writes
        + rls_helpers_private
        + ai_assist_text_budget
        + reviews_service_role_insert
        + vendor_tpin_smart_invoice
        + vendor_commission_overrides
        + whatsapp_opt_in_timestamp
        + shop_sticker_flag
        + drop_rb_a4_merge
        + lock_vendor_private_columns
        + cod_unverified_contact_phone
        + trial_starts_at_approval
        + lock_vendor_location_phone
        + product_questions_pending
        + pilot_hide
        + business_archetypes_more
        + wholesale_buyer
        + whatsapp_otp_send_limit
        + wa_safeguards
        + whatsapp_inbound
        + private_artifacts
        + cod_phone_confirm
        + backup_reader
        + tpin_unique
        + marketing_email_evidence
        + qa_flags
        + browser_read_columns_for_review_and_activity
        + browser_access_follows_the_apps
    )
    assert all(path.stat().st_size > 0 for path in sql_files)

    assert schema.manifest_digest(migrations, _manifest()) == schema.manifest_digest(
        migrations, _manifest()
    )


def test_production_and_unknown_targets_are_rejected() -> None:
    with pytest.raises(schema.SchemaConvergenceError, match="production project ref"):
        schema.assert_sandbox_target(
            target_kind="sandbox", target_project_ref=schema.PRODUCTION_PROJECT_REF
        )
    with pytest.raises(schema.SchemaConvergenceError, match="only target-kind=sandbox"):
        schema.assert_sandbox_target(
            target_kind="production", target_project_ref=schema.SANDBOX_PROJECT_REF
        )
    with pytest.raises(schema.SchemaConvergenceError, match="does not match"):
        schema.assert_sandbox_target(target_kind="sandbox", target_project_ref="not-a-project")


def test_contiguous_prefix_accepts_sandbox_ledger_and_reports_pending() -> None:
    versions = _repo_versions()
    pending = schema.assert_contiguous_ledger(
        repository_versions=versions, remote_versions=versions[:79]
    )
    assert pending == versions[79:]


@pytest.mark.parametrize(
    ("remote", "message"),
    [
        ([], "empty"),
        (["0001", "0001"], "duplicate"),
        (["0001", "0003"], "ordered repository prefix"),
        (["999999"], "ordered repository prefix"),
    ],
)
def test_contiguous_prefix_rejects_missing_reordered_or_unknown_history(
    remote: list[str], message: str
) -> None:
    with pytest.raises(schema.SchemaConvergenceError, match=message):
        schema.assert_contiguous_ledger(
            repository_versions=_repo_versions(), remote_versions=remote
        )


def test_contiguous_prefix_rejects_reordered_history() -> None:
    versions = _repo_versions()
    with pytest.raises(schema.SchemaConvergenceError, match="ordered repository prefix"):
        schema.assert_contiguous_ledger(
            repository_versions=versions, remote_versions=[versions[1], versions[0]]
        )


def test_rehearsal_requires_live_query_and_declared_completed_tip(tmp_path: Path) -> None:
    versions = _repo_versions()
    manifest = _manifest()
    cohort = schema.cohort_by_id(manifest, "dark-ship-foundation")
    end = versions.index(cohort["through_version"]) + 1
    ledger = tmp_path / "ledger.txt"
    ledger.write_text("\n".join(versions[:end]) + "\n", encoding="utf-8")

    result = schema.main(
        [
            "--migrations-dir",
            str(REPO_ROOT / "supabase" / "migrations"),
            "--cohorts-file",
            str(COHORTS_PATH),
            "--target-kind",
            "sandbox",
            "--target-project-ref",
            schema.SANDBOX_PROJECT_REF,
            "--ledger-file",
            str(ledger),
            "--ledger-source",
            "fixture",
            "--cohort",
            "dark-ship-foundation",
        ]
    )
    assert result == 1

    assert (
        schema.main(
            [
                "--migrations-dir",
                str(REPO_ROOT / "supabase" / "migrations"),
                "--cohorts-file",
                str(COHORTS_PATH),
                "--target-kind",
                "sandbox",
                "--target-project-ref",
                schema.SANDBOX_PROJECT_REF,
                "--ledger-file",
                str(ledger),
                "--ledger-source",
                "live-query",
                "--cohort",
                "dark-ship-foundation",
            ]
        )
        == 0
    )


def test_rehearsal_adapter_contains_no_apply_command_or_production_escape_hatch() -> None:
    script = REHEARSAL_SCRIPT.read_text(encoding="utf-8")
    for line in script.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        assert "supabase db push" not in line
    assert "select version from supabase_migrations.schema_migrations" in script
    assert "SCHEMA_TARGET_KIND" in script
    assert "production ref is forbidden" in script


def test_production_workflow_cannot_apply_schema() -> None:
    workflow = PRODUCTION_DEPLOY_WORKFLOW.read_text(encoding="utf-8")
    assert "supabase db push" not in workflow
    assert "workflow_dispatch" in workflow


def test_cli_refuses_green_result_without_ledger_file() -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(MODULE_PATH),
            "--target-kind",
            "sandbox",
            "--target-project-ref",
            schema.SANDBOX_PROJECT_REF,
            "--cohort",
            "dark-ship-foundation",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "ledger-file" in result.stderr


def _equivalence_manifest() -> dict[str, Any]:
    loaded = json.loads(EQUIVALENCE_PATH.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _physical_manifest() -> dict[str, Any]:
    loaded = json.loads(PHYSICAL_MANIFEST_PATH.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _physical_state(path: Path = PHYSICAL_LIVE) -> dict[str, Any]:
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def test_live_sandbox_fixture_requires_ledger_repair() -> None:
    repo_versions = _repo_versions()
    manifest = _equivalence_manifest()
    remote = schema.parse_ledger(LIVE_LEDGER.read_text(encoding="utf-8"))
    plan = schema.evaluate_staging_preflight(
        repository_versions=repo_versions,
        remote_versions=remote,
        manifest=manifest,
        migrations_dir=REPO_ROOT / "supabase" / "migrations",
        physical_manifest=_physical_manifest(),
        physical_state=_physical_state(),
    )
    assert plan.ledger_repair_required is True
    assert plan.schema_repair_required is True
    assert plan.unresolved_remote_versions == []
    assert len(plan.equivalent_remote_aliases) == 4
    assert len(plan.superseded_rehearsal_rows) == 3
    assert plan.truly_pending_repository_migrations == POST_REPAIR_PENDING_VERSIONS


def test_post_repair_ledger_allows_preflight_with_pending_migration_drift() -> None:
    repo_versions = _repo_versions()
    manifest = _equivalence_manifest()
    remote = schema.parse_ledger(POST_REPAIR_LEDGER.read_text(encoding="utf-8"))
    plan = schema.evaluate_staging_preflight(
        repository_versions=repo_versions,
        remote_versions=remote,
        manifest=manifest,
        migrations_dir=REPO_ROOT / "supabase" / "migrations",
        physical_manifest=_physical_manifest(),
        physical_state=_physical_state(),
    )
    assert plan.ledger_repair_required is False
    assert plan.unresolved_physical_drift == []
    assert plan.schema_apply_required is True
    assert plan.truly_pending_repository_migrations == POST_REPAIR_PENDING_VERSIONS
    assert any(
        "record_listing_view_defaults" in item for item in plan.pending_migration_physical_drift
    )
    assert plan.schema_repair_required is False


def test_post_push_canonical_physical_state_passes_full_parity() -> None:
    repo_versions = _repo_versions()
    manifest = _equivalence_manifest()
    remote = schema.parse_ledger("\n".join(repo_versions) + "\n")
    plan = schema.evaluate_staging_preflight(
        repository_versions=repo_versions,
        remote_versions=remote,
        manifest=manifest,
        migrations_dir=REPO_ROOT / "supabase" / "migrations",
        physical_manifest=_physical_manifest(),
        physical_state=_physical_state(PHYSICAL_POST_CANONICAL),
    )
    assert plan.ledger_repair_required is False
    assert plan.schema_repair_required is False
    assert plan.unresolved_physical_drift == []
    assert plan.pending_migration_physical_drift == []
    assert plan.schema_apply_required is False


def test_post_repair_ledger_without_physical_evidence_still_blocked() -> None:
    repo_versions = _repo_versions()
    manifest = _equivalence_manifest()
    remote = schema.parse_ledger(POST_REPAIR_LEDGER.read_text(encoding="utf-8"))
    plan = schema.evaluate_staging_preflight(
        repository_versions=repo_versions,
        remote_versions=remote,
        manifest=manifest,
        migrations_dir=REPO_ROOT / "supabase" / "migrations",
    )
    assert plan.ledger_repair_required is False
    assert plan.schema_repair_required is True
    assert plan.unresolved_physical_drift == [
        "physical state evidence required before staging deploy"
    ]


def test_superseded_ledger_removed_but_physical_drift_still_blocks() -> None:
    repo_versions = _repo_versions()
    manifest = _equivalence_manifest()
    remote = schema.parse_ledger(POST_REPAIR_LEDGER.read_text(encoding="utf-8"))
    plan = schema.evaluate_staging_preflight(
        repository_versions=repo_versions,
        remote_versions=remote,
        manifest=manifest,
        migrations_dir=REPO_ROOT / "supabase" / "migrations",
        physical_manifest=_physical_manifest(),
        physical_state=_physical_state(PHYSICAL_PRE_PARITY),
        rehearsal_baseline_state=_physical_state(),
    )
    assert plan.ledger_repair_required is False
    assert plan.schema_repair_required is True
    assert plan.unresolved_physical_drift


def test_live_sandbox_fails_canonical_default_check() -> None:
    drift = schema.evaluate_physical_parity(
        manifest=_physical_manifest(),
        state=_physical_state(),
    )
    assert any("record_listing_view_defaults" in item for item in drift)


def test_live_sandbox_default_drift_is_pending_before_migration() -> None:
    pending, unresolved = schema.classify_physical_drift(
        manifest=_physical_manifest(),
        state=_physical_state(),
        pending_versions=[
            "20260812090000",
            "20260813064106",
            "20260813150000",
            "20260813160000",
            "20260813160100",
            "20260813160200",
            "20260815194500",
            "20260815230000",
        ],
    )
    assert any("record_listing_view_defaults" in item for item in pending)
    assert not any("record_listing_view_defaults" in item for item in unresolved)


def test_pre_parity_replay_state_fails_canonical_manifest() -> None:
    drift = schema.evaluate_physical_parity(
        manifest=_physical_manifest(),
        state=_physical_state(PHYSICAL_PRE_PARITY),
    )
    assert drift


def test_wrong_record_listing_view_signature_blocks() -> None:
    state = _physical_state()
    six_arg = (
        "public.record_listing_view("
        "p_session_id uuid, p_listing_id uuid, p_day date, p_view_kind text, "
        "p_surface text, p_viewer_user_id uuid)"
    )
    four_arg = (
        "public.record_listing_view("
        "p_session_id uuid, p_listing_id uuid, p_day date, p_view_kind text)"
    )
    bad = dict(state)
    bad_functions = dict(state["functions"])
    bad_functions.pop(six_arg)
    bad_functions[four_arg] = {
        "security": "definer",
        "arguments": ("p_session_id uuid, p_listing_id uuid, p_day date, p_view_kind text"),
        "search_path": ["public"],
        "grants": ["service_role"],
    }
    bad["functions"] = bad_functions
    bad["absent_functions"] = []
    drift = schema.evaluate_physical_parity(manifest=_physical_manifest(), state=bad)
    assert any("record_listing_view" in item for item in drift)


def test_wrong_has_role_privilege_blocks() -> None:
    state = _physical_state()
    bad = dict(state)
    bad_functions = dict(state["functions"])
    bad_functions["public.has_role(required_role text)"] = {
        "security": "definer",
        "arguments": "required_role text",
        "search_path": ["public"],
        "grants": ["anon", "authenticated", "postgres", "service_role"],
    }
    bad["functions"] = bad_functions
    drift = schema.evaluate_physical_parity(manifest=_physical_manifest(), state=bad)
    assert any("public_has_role_invoker" in item for item in drift)


def test_wrong_bump_rate_counter_grants_blocks() -> None:
    state = _physical_state()
    bad = dict(state)
    bad_functions = dict(state["functions"])
    bad_functions[
        "public.bump_rate_counter(p_scope text, p_key text, p_window interval, p_limit integer)"
    ] = {
        "security": "definer",
        "arguments": "p_scope text, p_key text, p_window interval, p_limit integer",
        "search_path": ["public", "private", "extensions"],
        "grants": ["anon", "authenticated", "postgres", "service_role"],
    }
    bad["functions"] = bad_functions
    drift = schema.evaluate_physical_parity(manifest=_physical_manifest(), state=bad)
    assert any("bump_rate_counter_grants" in item for item in drift)


def test_missing_service_role_grant_blocks() -> None:
    state = _physical_state(PHYSICAL_POST_CANONICAL)
    bad = dict(state)
    bad_functions = dict(state["functions"])
    key = (
        "public.record_listing_view("
        "p_session_id uuid, p_listing_id uuid, p_day date, p_view_kind text, "
        "p_surface text, p_viewer_user_id uuid)"
    )
    bad_functions[key] = {
        **bad_functions[key],
        "grants": ["postgres"],
    }
    bad["functions"] = bad_functions
    drift = schema.evaluate_physical_parity(manifest=_physical_manifest(), state=bad)
    assert any("missing execute grantees: service_role" in item for item in drift)


def test_all_execute_grants_missing_blocks() -> None:
    state = _physical_state(PHYSICAL_POST_CANONICAL)
    bad = dict(state)
    bad_functions = dict(state["functions"])
    key = "private.is_verified_business(uid uuid)"
    bad_functions[key] = {
        **bad_functions[key],
        "grants": [],
    }
    bad["functions"] = bad_functions
    drift = schema.evaluate_physical_parity(manifest=_physical_manifest(), state=bad)
    assert any("private_is_verified_business_grants" in item for item in drift)
    assert any("missing execute grantees" in item for item in drift)


def test_wrong_alias_hash_rejected(tmp_path: Path) -> None:
    manifest = _equivalence_manifest()
    bad_manifest = dict(manifest)
    bad_aliases = [dict(item) for item in manifest["exact_aliases"]]
    bad_aliases[0]["canonical_normalized_sha256"] = "0" * 64
    bad_manifest["exact_aliases"] = bad_aliases
    bad_path = tmp_path / "bad-equivalence.json"
    bad_path.write_text(json.dumps(bad_manifest) + "\n", encoding="utf-8")
    with pytest.raises(schema.SchemaConvergenceError, match="hash mismatch"):
        schema.verify_alias_hashes(
            migrations_dir=REPO_ROOT / "supabase" / "migrations",
            manifest=bad_manifest,
        )


def test_unknown_remote_rehearsal_rejected(tmp_path: Path) -> None:
    manifest = _equivalence_manifest()
    remote = schema.parse_ledger(LIVE_LEDGER.read_text(encoding="utf-8")) + ["20991231235959"]
    plan = schema.classify_staging_ledger(
        repository_versions=_repo_versions(),
        remote_versions=remote,
        manifest=manifest,
    )
    assert plan.unresolved_remote_versions == ["20991231235959"]


def test_partial_equivalence_mapping_rejected(tmp_path: Path) -> None:
    manifest = _equivalence_manifest()
    bad_aliases = [dict(item) for item in manifest["exact_aliases"]]
    bad_aliases[0]["equivalence"] = "schema_equivalent"
    bad_manifest = dict(manifest)
    bad_manifest["exact_aliases"] = bad_aliases
    with pytest.raises(schema.SchemaConvergenceError, match="unsupported alias equivalence"):
        schema.verify_alias_hashes(
            migrations_dir=REPO_ROOT / "supabase" / "migrations",
            manifest=bad_manifest,
        )


def test_duplicate_remote_alias_manifest_rejected() -> None:
    manifest = _equivalence_manifest()
    dup = dict(manifest)
    dup["exact_aliases"] = manifest["exact_aliases"] + [manifest["exact_aliases"][0]]
    with pytest.raises(schema.SchemaConvergenceError, match="duplicate remote aliases"):
        schema.classify_staging_ledger(
            repository_versions=_repo_versions(),
            remote_versions=schema.parse_ledger(LIVE_LEDGER.read_text(encoding="utf-8")),
            manifest=dup,
        )


def test_canonical_migration_hash_staleness_rejected() -> None:
    manifest = _equivalence_manifest()
    bad_manifest = dict(manifest)
    bad_entries = [dict(item) for item in manifest["canonical_migrations"]]
    bad_entries[0]["canonical_normalized_sha256"] = "0" * 64
    bad_manifest["canonical_migrations"] = bad_entries
    with pytest.raises(schema.SchemaConvergenceError, match="hash mismatch"):
        schema.verify_canonical_migration_hashes(
            migrations_dir=REPO_ROOT / "supabase" / "migrations",
            manifest=bad_manifest,
        )


def test_manifest_self_sha_rewrite_does_not_affect_validation(tmp_path: Path) -> None:
    manifest_path = tmp_path / "equivalence.json"
    manifest = _equivalence_manifest()
    tampered = dict(manifest)
    tampered["verified_source_sha"] = "deadbeef" * 5
    manifest_path.write_text(json.dumps(tampered) + "\n", encoding="utf-8")
    loaded = schema.load_equivalence_manifest(manifest_path)
    schema.verify_alias_hashes(
        migrations_dir=REPO_ROOT / "supabase" / "migrations",
        manifest=loaded,
    )
    schema.verify_canonical_migration_hashes(
        migrations_dir=REPO_ROOT / "supabase" / "migrations",
        manifest=loaded,
    )


def test_staging_preflight_cli_blocks_live_fixture() -> None:
    expected_sha = subprocess.check_output(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], text=True
    ).strip()
    result = subprocess.run(
        [
            sys.executable,
            str(MODULE_PATH),
            "--staging-preflight",
            "--json-plan",
            "--expected-source-sha",
            expected_sha,
            "--target-kind",
            "sandbox",
            "--target-project-ref",
            schema.SANDBOX_PROJECT_REF,
            "--ledger-file",
            str(LIVE_LEDGER),
            "--physical-state-file",
            str(PHYSICAL_LIVE),
            "--ledger-source",
            "live-query",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert schema.STAGING_LEDGER_REPAIR_REQUIRED in result.stderr


def test_staging_preflight_cli_accepts_post_repair_fixture() -> None:
    expected_sha = subprocess.check_output(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], text=True
    ).strip()
    result = subprocess.run(
        [
            sys.executable,
            str(MODULE_PATH),
            "--staging-preflight",
            "--json-plan",
            "--expected-source-sha",
            expected_sha,
            "--target-kind",
            "sandbox",
            "--target-project-ref",
            schema.SANDBOX_PROJECT_REF,
            "--ledger-file",
            str(POST_REPAIR_LEDGER),
            "--physical-state-file",
            str(PHYSICAL_LIVE),
            "--ledger-source",
            "live-query",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ledger_repair_required"] is False
    assert payload["schema_repair_required"] is False
    assert payload["schema_apply_required"] is True
    assert payload["attestation"]["candidate_sha"] == expected_sha
    assert payload["attestation"]["migration_set_sha256"]
    assert payload["attestation"]["equivalence_manifest_sha256"]
    assert payload["attestation"]["physical_manifest_sha256"]


def test_preflight_adapter_forbids_manifest_self_mutation() -> None:
    script = PREFLIGHT_SCRIPT.read_text(encoding="utf-8")
    assert "bind-staging-manifest-sha.py" not in script
    assert "working tree must be clean" in script
    assert "preflight validation mutated tracked files" in script


def test_deploy_staging_runs_preflight_before_db_push() -> None:
    workflow = DEPLOY_STAGING_WORKFLOW.read_text(encoding="utf-8")
    preflight = workflow.index("preflight-staging-schema-convergence.sh")
    routing = workflow.index("unset PGHOST PGHOSTADDR PGPORT PGSERVICE PGSERVICEFILE PGOPTIONS")
    adoption = workflow.index("python3 scripts/ci/guard_shared_service_adoption.py")
    push = workflow.index('supabase db push --db-url "${SUPABASE_DB_URL}" --include-all')
    reconcile = workflow.index("reconcile-staging-migrations.sh")
    assert preflight < routing < adoption < push < reconcile
    assert "STAGING_LEDGER_REPAIR_REQUIRED" in workflow
    assert "STAGING_SCHEMA_REPAIR_REQUIRED" in workflow


def test_preflight_adapter_forbids_production_and_db_push() -> None:
    script = PREFLIGHT_SCRIPT.read_text(encoding="utf-8")
    for line in script.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        assert "supabase db push" not in line
    assert "production ref is forbidden" in script
    assert "schema_convergence.py" in script
    assert "extract-physical-schema-state.sql" in script
