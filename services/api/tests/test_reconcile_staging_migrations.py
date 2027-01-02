"""Repository-only controls for staging migration reconciliation."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
MODULE_PATH = REPO_ROOT / "scripts" / "ci" / "reconcile_staging_migrations.py"
LIVE_LEDGER = REPO_ROOT / "scripts/ci/fixtures/sandbox-live-ledger-20260813.txt"
POST_REPAIR_LEDGER = REPO_ROOT / "scripts/ci/fixtures/sandbox-post-repair-ledger-20260813.txt"
# Independently maintained inventory of migrations that were not present in the
# immutable 2026-08-13 post-repair ledger fixture.  Keep the captured ledger
# bytes untouched: repository migrations appended after that snapshot belong
# here and must remain visibly pending.
PENDING_REPAIR_VERSIONS = {
    "20260812090000",
    "20260813064106",
    "20260813150000",
    "20260813160000",
    "20260813160100",
    "20260813160200",
    "20260815194500",
    "20260815230000",
    # Repo migrations added after the 2026-08-13 post-repair ledger snapshot.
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
    "20261009110000",
    "20261009100000",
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
    # In-app notification center tables + triggers (additive, reversible).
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
    # Analytics v2 (Intelligence 1A/1B, flags default off): additive tables/functions.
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
    # Vendor listing plans + least(KYC, plan) admission guard (additive, reversible).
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
    # Clips pilot allowlist + service packages (feat/clips-pilot-service-packages).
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
    # ZRA: vendor TPIN + order Smart Invoice no (additive, documented down).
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
    # Inbound WhatsApp messages / admin support inbox (additive, documented down).
    "20261222170000",
    "20261222172000",
    "20261222173000",
    "20261222175000",
    "20261222180000",
    "20261223220000",
    # One flag per person per Q&A item (additive, documented down).
    "20261223221000",
    # Browser read columns for review and activity (additive, documented down).
    "20261225100000",
    # Browser access follows the apps (additive, documented down).
    "20261225110000",
}


def _module() -> Any:
    spec = importlib.util.spec_from_file_location("reconcile_staging_migrations", MODULE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


reconcile: Any = _module()


def _repo_versions() -> list[str]:
    versions: list[str] = reconcile.repo_migration_versions(REPO_ROOT / "supabase" / "migrations")
    return versions


def _repo_versions_applied_after_repair() -> list[str]:
    return [version for version in _repo_versions() if version not in PENDING_REPAIR_VERSIONS]


def test_matching_repository_remote_succeeds(tmp_path: Path) -> None:
    repo_versions = _repo_versions()
    ledger = tmp_path / "ledger.txt"
    ledger.write_text("\n".join(repo_versions) + "\n", encoding="utf-8")
    reconcile.reconcile_versions(repo_versions, reconcile.parse_remote_versions(ledger.read_text()))


def test_missing_repository_migration_fails(tmp_path: Path) -> None:
    repo_versions = _repo_versions()
    remote = repo_versions[:-1]
    with pytest.raises(reconcile.MigrationReconcileError, match="missing repository migrations"):
        reconcile.reconcile_versions(repo_versions, remote)


def test_live_sandbox_ledger_with_aliases_fails(tmp_path: Path) -> None:
    repo_versions = _repo_versions()
    remote = reconcile.parse_remote_versions(LIVE_LEDGER.read_text(encoding="utf-8"))
    with pytest.raises(reconcile.MigrationReconcileError, match="missing repository migrations"):
        reconcile.reconcile_versions(repo_versions, remote)


def test_post_repair_canonical_prefix_passes_with_pending_tip() -> None:
    remote = reconcile.parse_remote_versions(POST_REPAIR_LEDGER.read_text(encoding="utf-8"))
    reconcile.reconcile_versions(_repo_versions_applied_after_repair(), remote)


def test_post_repair_ledger_does_not_accept_rehearsal_rows() -> None:
    remote = reconcile.parse_remote_versions(POST_REPAIR_LEDGER.read_text(encoding="utf-8"))
    extra = remote + ["20260813072110"]
    with pytest.raises(reconcile.MigrationReconcileError, match="absent from repository"):
        reconcile.reconcile_versions(_repo_versions_applied_after_repair(), extra)


def test_appended_repository_migration_remains_pending() -> None:
    """A future repository tip must not turn a historical snapshot green."""
    appended_version = "29991231235959"
    repository_versions = [*_repo_versions(), appended_version]
    remote = reconcile.parse_remote_versions(POST_REPAIR_LEDGER.read_text(encoding="utf-8"))

    with pytest.raises(reconcile.MigrationReconcileError, match=appended_version):
        reconcile.reconcile_versions(repository_versions, remote)


def test_cli_live_fixture_fails() -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(MODULE_PATH),
            "--migrations-dir",
            str(REPO_ROOT / "supabase" / "migrations"),
            "--remote-versions-file",
            str(LIVE_LEDGER),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "missing repository migrations" in result.stderr


def test_cli_post_repair_prefix_reports_missing_pending() -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(MODULE_PATH),
            "--migrations-dir",
            str(REPO_ROOT / "supabase" / "migrations"),
            "--remote-versions-file",
            str(POST_REPAIR_LEDGER),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "missing repository migrations" in result.stderr
    assert "20261009110000" in result.stderr
    assert "20261009124801" in result.stderr
    assert "20261011120000" in result.stderr
