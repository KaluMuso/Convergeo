"""Capture only genuinely generated types and bounded nonsecret CI provenance."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
TYPES_PATH = "packages/types/src/db.ts"
MANIFEST_PATH = "typegen-artifact-manifest.json"
CLI_VERSION = "2.109.1"
META_IMAGE = (
    "ghcr.io/supabase/postgres-meta@sha256:"
    "a84cc713585eea7b401e4a2561ec4a1e48c87083d1c7ecb4502f204bb4391300"
)
META_ALIAS = "public.ecr.aws/supabase/postgres-meta:v0.96.6"
MIGRATION_COUNT = 248
REPAIR_ORDER = ["20261009100000", "20261009110000", "20261009124801", "20261011120000"]
# Reviewed variants (#762), money-path reconciliation (#759 into #718) and the
# 2026-11 queued features (#764-#768) replay after repairs, in filename order.
POST_REPAIR_ORDER = [
    "20261107120000",
    "20261107130000",
    "20261107140000",
    "20261107150000",
    "20261107160000",
    # #766 feed/retention, #765 brand theme, #768 courier dispatch, #767 Ask quotas.
    "20261108100000",
    "20261108110000",
    "20261108120000",
    "20261109100000",
    "20261109120000",
    # #777 pilot fixes: Band B fallback, fulfilment choices, cancel stock release.
    "20261113060000",
    "20261113070000",
    "20261113071000",
    # Pilot money/dispatch fixes: delivery_revenue ledger account kind + seed (additive).
    "20261113120500",
    # In-app notification center tables + triggers (additive, reversible).
    "20261113130000",
    # Rate-limit scope constraint re-sync: notification/checkout-group scopes (additive, reversible).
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
    # Event ticket integrity: sold-ticket validity, promo limit, organiser advance receivable (additive).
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
    # Clips pilot allowlist + service packages (additive).
    "20261124090000",
    "20261124090100",
    # T8 social contacts, requests, blocks and 1:1 chat (additive, documented down).
    "20261124120000",
    # Ask Vergeo service-role checks use auth.role() (rewrite in place, no down).
    "20261126190000",
    # Ask Vergeo answer log + auditor findings (additive tables, trigger-based admin alert).
    "20261127090000",
    # Vendor sourcing hub: supplier types, made-in-Zambia flag, import requests (additive, documented down).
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
    # Admin category icon / banner / banner copy (additive table, documented down).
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
    # Pilot-hide feature flags (seven rows, all enabled=true at seed).
    "20261214200000",
    # Vendor business archetypes: transporter, institution (additive, documented down).
    "20261219200000",
    # Wholesale buyer flag (seeded OFF; documented down).
    "20261220120000",
    # WhatsApp sign-in code send limit (additive, documented down).
    "20261221220000",
    # WhatsApp vendor safeguards (service-only tables; documented down).
    "20261222161000",
    # Inbound WhatsApp messages + admin support inbox queue (RLS on, no policies).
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
TAIL_ORDER = REPAIR_ORDER + POST_REPAIR_ORDER
Run = Callable[[list[str], Path], str]


class CaptureError(ValueError):
    pass


def require(condition: bool, code: str) -> None:
    if not condition:
        raise CaptureError(code)


def command(args: list[str], cwd: Path) -> str:
    # CLI home discovery works without inheriting user credentials/configuration.
    with tempfile.TemporaryDirectory(prefix="typegen-proof-home-") as tool_home:
        result = subprocess.run(
            args,
            cwd=cwd,
            env={"PATH": os.environ.get("PATH", os.defpath), "HOME": tool_home},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
    return result.stdout.rstrip("\r\n")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def blob(data: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def context(root: Path, env: Mapping[str, str], run: Run) -> dict[str, Any]:
    require(env.get("TYPEGEN_GENERATION_OUTCOME") == "success", "generation_not_successful")
    require(env.get("TYPEGEN_RESET_OUTCOME") == "success", "reset_not_successful")
    require(env.get("TYPEGEN_META_OUTCOME") == "success", "qualified_meta_not_successful")
    require(
        env.get("GITHUB_ACTIONS") == "true" and env.get("RUNNER_ENVIRONMENT") == "github-hosted",
        "hosted_identity_required",
    )
    require(env.get("GITHUB_REPOSITORY") == "KaluMuso/Convergeo", "repository_identity_required")
    require(env.get("GITHUB_WORKSPACE") == str(root.resolve()), "workspace_identity_required")
    require(not env.get("SUPABASE_PROJECT_ID"), "remote_project_forbidden")
    require(
        platform.system() == "Linux" and platform.machine() == "x86_64",
        "qualified_platform_required",
    )
    commit = run(["git", "rev-parse", "HEAD"], root)
    tree = run(["git", "rev-parse", "HEAD^{tree}"], root)
    require(
        # Jobs check out the workflow's QUALIFICATION_SHA (github.sha unless a
        # coordinator review branch qualifies its exact PR head).
        bool(re.fullmatch(r"[a-f0-9]{40}", commit))
        and commit == (env.get("QUALIFICATION_SHA") or env.get("GITHUB_SHA")),
        "source_sha_mismatch",
    )
    require(bool(re.fullmatch(r"[a-f0-9]{40}", tree)), "source_tree_invalid")
    for key in ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT"):
        require(bool(re.fullmatch(r"[1-9][0-9]*", env.get(key, ""))), "run_identity_required")
    dirty = run(["git", "status", "--porcelain", "--untracked-files=no"], root)
    require(
        all(line == " M " + TYPES_PATH for line in dirty.splitlines()), "unrelated_tracked_change"
    )
    return {
        "commit": commit,
        "tree": tree,
        "run_id": env["GITHUB_RUN_ID"],
        "run_attempt": env["GITHUB_RUN_ATTEMPT"],
    }


def inputs(root: Path, run: Run) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    tracked: dict[str, tuple[str, str]] = {}
    for row in run(
        ["git", "ls-tree", "-rz", "HEAD", "supabase/migrations", TYPES_PATH], root
    ).split("\0"):
        if not row:
            continue
        metadata, name = row.split("\t", 1)
        mode, kind, identity = metadata.split()
        require(kind == "blob" and mode in {"100644", "100755"}, "linked_or_special_source")
        tracked[name] = (mode, identity)
    files = sorted((root / "supabase/migrations").glob("*.sql"))
    names = {str(path.relative_to(root)) for path in files}
    require(
        names == {name for name in tracked if name.endswith(".sql")}, "migration_inventory_mismatch"
    )
    rows = []
    for path in files:
        name = str(path.relative_to(root))
        require(
            not path.is_symlink() and path.resolve() == root.resolve() / name, "linked_migration"
        )
        data = path.read_bytes()
        version = path.name.split("_", 1)[0]
        require(bool(data) and bool(re.fullmatch(r"[0-9]+", version)), "invalid_migration")
        require(blob(data) == tracked[name][1], "migration_source_mismatch")
        rows.append(
            {
                "path": name,
                "version": version,
                "git_blob": tracked[name][1],
                "sha256": sha256(data),
                "bytes": len(data),
            }
        )
    versions = [row["version"] for row in rows]
    require(
        len(rows) == len(set(versions)) == MIGRATION_COUNT and versions[-len(TAIL_ORDER) :] == TAIL_ORDER,
        "migration_union_or_order_mismatch",
    )
    generated = root / TYPES_PATH
    require(
        not generated.is_symlink() and generated.resolve() == root.resolve() / TYPES_PATH,
        "linked_generated_file",
    )
    data = generated.read_bytes()
    require(0 < len(data) <= 20_000_000, "generated_file_empty_or_oversized")
    text = data.decode("utf-8")
    require("export type Json" in text and "export type Database" in text, "generated_file_invalid")
    require(TYPES_PATH in tracked, "committed_types_missing")
    return rows, {
        "path": TYPES_PATH,
        "sha256": sha256(data),
        "bytes": len(data),
        "git_blob": blob(data),
        "committed_git_blob": tracked[TYPES_PATH][1],
    }


def tools(root: Path, run: Run) -> dict[str, Any]:
    require(run(["supabase", "--version"], root) == CLI_VERSION, "cli_version_mismatch")
    fmt = "{{.Id}}|{{.Os}}|{{.Architecture}}|{{json .RepoDigests}}"
    identity, system, architecture, digests = run(
        ["docker", "image", "inspect", "--format", fmt, META_IMAGE], root
    ).split("|", 3)
    require(bool(re.fullmatch(r"sha256:[a-f0-9]{64}", identity)), "meta_image_identity_invalid")
    require(
        system == "linux" and architecture == "amd64" and META_IMAGE in json.loads(digests),
        "meta_digest_or_platform_mismatch",
    )
    require(
        run(["docker", "image", "inspect", "--format", "{{.Id}}", META_ALIAS], root) == identity,
        "meta_alias_mismatch",
    )
    return {
        "supabase_cli": CLI_VERSION,
        "platform": "linux/amd64",
        "postgres_meta_ref": META_IMAGE,
        "postgres_meta_image_id": identity,
        "postgres_meta_alias": META_ALIAS,
        "python": platform.python_version(),
    }


def capture(root: Path, env: Mapping[str, str], run: Run = command) -> dict[str, Any]:
    source = context(root, env, run)
    migrations, generated = inputs(root, run)
    tool_info = tools(root, run)
    result = {
        "version": 1,
        "source": source,
        "tools": tool_info,
        "generation": {
            "local_reset_outcome": "success",
            "qualified_meta_outcome": "success",
            "generation_outcome": "success",
            "authority": "existing local scripts/gen-types.sh step",
            "ledger_scope": (
                "repository inventory and successful full local reset; no independent ledger query"
            ),
        },
        "migration_count": MIGRATION_COUNT,
        "migrations": migrations,
        "generated": generated,
    }
    output = root / MANIFEST_PATH
    require(not output.exists() and not output.is_symlink(), "manifest_already_exists")
    # Exclusive creation only after every source/tool/generated-file check passed.
    with output.open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(result, indent=2) + "\n")
    return result


def verify(root: Path, env: Mapping[str, str], run: Run = command) -> None:
    source = context(root, env, run)
    migrations, generated = inputs(root, run)
    output = root / MANIFEST_PATH
    require(not output.is_symlink(), "linked_manifest")
    raw = output.read_text()
    result = json.loads(raw)
    require(raw == json.dumps(result, indent=2) + "\n", "manifest_noncanonical_or_duplicate_keys")
    require(
        set(result)
        == {
            "version",
            "source",
            "tools",
            "generation",
            "migration_count",
            "migrations",
            "generated",
        },
        "manifest_shape_invalid",
    )
    require(result["version"] == 1 and result["source"] == source, "manifest_source_mismatch")
    require(
        result["migration_count"] == MIGRATION_COUNT and result["migrations"] == migrations,
        "manifest_migration_mismatch",
    )
    require(result["generated"] == generated, "manifest_generated_mismatch")
    require(
        result["generation"]
        == {
            "local_reset_outcome": "success",
            "qualified_meta_outcome": "success",
            "generation_outcome": "success",
            "authority": "existing local scripts/gen-types.sh step",
            "ledger_scope": (
                "repository inventory and successful full local reset; no independent ledger query"
            ),
        },
        "manifest_generation_mismatch",
    )
    recorded = result["tools"]
    require(
        set(recorded)
        == {
            "supabase_cli",
            "platform",
            "postgres_meta_ref",
            "postgres_meta_image_id",
            "postgres_meta_alias",
            "python",
        },
        "manifest_tool_shape_invalid",
    )
    require(
        recorded["supabase_cli"] == CLI_VERSION
        and recorded["platform"] == "linux/amd64"
        and recorded["postgres_meta_ref"] == META_IMAGE
        and recorded["postgres_meta_alias"] == META_ALIAS
        and recorded["python"] == platform.python_version()
        and bool(re.fullmatch(r"sha256:[a-f0-9]{64}", recorded["postgres_meta_image_id"])),
        "manifest_tool_identity_invalid",
    )
    require(recorded == tools(root, run), "manifest_actual_tool_mismatch")


def main(argv: list[str]) -> int:
    try:
        require(len(argv) == 2 and argv[1] in {"capture", "verify"}, "invalid_command")
        if argv[1] == "capture":
            capture(ROOT, os.environ)
        else:
            verify(ROOT, os.environ)
    except CaptureError as error:
        print(f"FAIL: typegen artifact {error}", file=sys.stderr)
        return 1
    except Exception:
        # Neither command errors nor file payloads/environment are public diagnostics.
        print("FAIL: typegen artifact input or tool unavailable", file=sys.stderr)
        return 1
    print("PASS: bounded generated-type artifact provenance")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
