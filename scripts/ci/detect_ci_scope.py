#!/usr/bin/env python3
"""Decide which CI tiers a change set needs (CI-SPEED).

Required status checks must ALWAYS report, so no workflow uses `paths:` filters.
Instead a cheap `changes` job runs this script and every expensive job gates itself
with a job-level `if:` on one of the outputs below. A job skipped by `if:` reports
"skipped", which GitHub counts as passing for required checks (unlike a workflow
skipped by `paths:`, which stays pending forever).

Fail-open by design: any doubt (missing base, diff failure, workflow/CI-script
change, the isolated coordinator review lane) turns EVERYTHING on. Pushes to
master and the nightly schedule always run every tier, so a gate that a pull
request skipped is still enforced on master before anything ships.

Outputs (written as `name=true|false` lines to $GITHUB_OUTPUT and echoed):

  docs_only     only documentation changed (see DOC_ONLY below)
  run_js        JavaScript / TypeScript (docs_only -> lint-only in the js job)
  run_python    Python API shards
  run_security  Security gates (headers + authz matrix); off for docs/test/copy-only PRs
  run_db_light  Migration replay, RLS matrix, Money DB-trigger, COD container smoke
  run_typegen   Database / typegen drift (~45 min migration-ledger proof)
  run_heavy     critical / financial real-stack + coordinator acceptance
  run_perf      Bundle, image lint & Lighthouse (perf.yml; apps/packages only)

Optional path-filter inputs (from dorny/paths-filter in ci.yml; unset on non-PR runs):

  FILTER_API, FILTER_DB, FILTER_WEB, FILTER_DOCS — logged for audit; tier logic
  still uses the git diff (fail-open when the diff is unknown).
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from collections.abc import Iterable

# Documentation that cannot influence any gate. Only these file shapes count:
# markdown anywhere, anything under prompts/, and non-executable doc assets.
# Other files under docs/ (txt/sql/json) are read by tests and real-stack gates
# (for example docs/ops/lenco/f2-required-nodes.txt), so they are NOT docs-only.
DOC_ONLY = re.compile(
    r"^(?:.*\.mdx?$|prompts/.*|docs/.*\.(?:md|mdx|pdf|png|jpe?g|svg|html)$)"
)

# Anything here can change how every gate behaves, so it forces the full set.
INFRA = re.compile(
    r"^(?:\.github/|scripts/ci/|scripts/qa/|scripts/gen-types\.sh$|infra/|policy/|"
    r"lefthook\.yml$|commitlint\.config\.cjs$|\.nvmrc$|"
    r"services/api/(?:pyproject\.toml|uv\.lock|\.python-version|mypy\.ini|ruff\.toml)$)"
)

FRONTEND = re.compile(
    r"^(?:apps/|packages/|e2e/|patches/|load/|package\.json$|pnpm-lock\.yaml$|"
    r"pnpm-workspace\.yaml$|turbo\.json$|lighthouserc\.json$|vercel\.json$|"
    r"eslint\.config\.mjs$|tsconfig\.base\.json$)"
)

# packages/types/src/db.ts is generated from the schema by the typegen job.
DB = re.compile(
    r"^(?:supabase/|packages/types/src/db\.ts$|scripts/(?:db|seed)/|scripts/seed.*\.py$)"
)

# Inputs of the typegen/migration-ledger proof. Any PR (including those into
# release/*) touching these must run "Database / typegen drift".
TYPEGEN_INPUTS = re.compile(r"^(?:supabase/migrations/|packages/types/)")

API = re.compile(r"^(?:services/api/|infra/api\.Dockerfile$)")

# Heavy Postgres / typegen / container gates (T40).
HEAVY_DB = re.compile(
    r"^(?:services/api/|supabase/|packages/types/|scripts/ci/|infra/api\.Dockerfile$)"
)

WEB = re.compile(r"^(?:apps/|packages/)")

# Money, auth and migration paths. A change here keeps every real-stack tier on,
# whatever branch the pull request targets (release-train lesson: the merge that
# bypassed real-stack tests only touched release-targeted money paths).
MONEY = re.compile(
    r"^(?:"
    r"services/api/app/services/(?:payments|ledger|escrow|orders|refunds|payouts|cod)"
    r"|services/api/app/routers/(?:cod|checkout|payments_card|payment_status|orders_create|"
    r"order_|customer_orders|refunds|returns|vendor_payouts|vendor_orders|"
    r"internal_payouts|internal_payment|internal_order|internal_reconciliation|"
    r"internal_release|webhooks_lenco|auth_guard|admin_orders|admin_roles|admin_governance)"
    r"|services/api/app/core/auth"
    r"|services/api/app/(?:deps|db|settings)\.py$"
    r"|services/api/app/middleware/"
    r"|services/api/tests/rls/"
    r"|supabase/migrations/"
    r"|supabase/functions/"
    r"|supabase/config\.toml$"
    r"|.*(?:^|/)auth[^/]*(?:/|\.py$|\.tsx?$)"
    r")"
)

# Unit-test-only files (ported from draft #1274). Production code, fixtures,
# DB-backed/real-stack suites (_db, _pg), the authz matrix, tests/rls and any test
# file ci.yml names (test_detect_ci_scope checks this) are deliberately NOT here:
# they feed the heavy gates. A test-only change cannot alter the shipped bundle, the
# migration ledger or the real-stack money path, so perf, typegen and real-stack
# are skipped on the PR and still run on master.
# API test files that any workflow or CI script/manifest names are run by a dedicated
# DB/real-stack/special job, so they never count as test-only. The list is derived from
# those files at import time (not hand-kept). pytest-file-weights.json lists every test
# for shard balancing and this module/its test only mention names in prose: both skipped.
_REPO = Path(__file__).resolve().parents[2]
_NAME_SCAN_SKIP = {"pytest-file-weights.json", "detect_ci_scope.py", "test_detect_ci_scope.py"}
_TEST_NAME = re.compile(r"\btests/(test_[A-Za-z0-9_]+)\.py")


def ci_named_tests(repo: Path = _REPO) -> frozenset[str]:
    sources = list((repo / ".github/workflows").glob("*.yml"))
    for pattern in ("*.txt", "*.json", "*.py"):
        sources += list((repo / "scripts/ci").glob(pattern))
    names: set[str] = set()
    for path in sources:
        if path.name in _NAME_SCAN_SKIP:
            continue
        try:
            names.update(_TEST_NAME.findall(path.read_text(encoding="utf-8", errors="replace")))
        except OSError:
            continue
    return frozenset(names)


CI_NAMED_TESTS = ci_named_tests()
# Fail open: if the scan found nothing (files missing), no API test is test-only.
_NAMED_EXCLUDE = "|".join(sorted(CI_NAMED_TESTS)) or r"[^/]*"

TEST_ONLY = re.compile(
    r"^(?:"
    r"services/api/tests/(?!(?:" + _NAMED_EXCLUDE + r")\.py$)"
    r"test_(?!.*(?:_db|_pg|real_stack|rls|authz_matrix))[^/]*\.py"
    r"|(?:apps|packages)/.*(?:\.(?:test|spec)\.tsx?|/__tests__/[^/]+\.tsx?)"
    r")$"
)

# Copy-only: translation message catalogs. They cannot change auth, headers, the DB
# or money logic, so security gates, RLS, migration replay and real-stack are
# skipped on the PR (JS lint/tests and Python API still run: API tests read en.json).
COPY_ONLY = re.compile(
    r"^(?:packages/i18n/messages/[^/]+\.json|apps/[^/]+/messages/[^/]+\.json)$"
)

# API tests that read frontend/workspace files (fixtures, registry JSON, generated
# types, install manifests). A frontend-only PR skips the Python API shards unless
# it touches one of these.
API_READS_FRONTEND = re.compile(
    r"^(?:apps/customer/(?:package\.json|next\.config)|apps/admin/lib/roles-api)"
)

# Safe-to-skip sets. Python shards are skipped only when EVERY changed file is an
# app source file (packages/, e2e/, root manifests and unknown paths are read by
# API tests); JS is skipped only when EVERY changed file is under services/api/.
APPS_ONLY = re.compile(r"^apps/")
API_ONLY = re.compile(r"^services/api/")

COORDINATOR_REVIEW_PREFIX = "codex/coordinator-ci-review-"

OUTPUTS = (
    "docs_only",
    "run_js",
    "run_python",
    "run_security",
    "run_db_light",
    "run_typegen",
    "run_heavy",
    "run_perf",
)


def _any(pattern: re.Pattern[str], files: Iterable[str]) -> bool:
    return any(pattern.match(path) for path in files)


def classify(
    files: list[str] | None,
    *,
    event_name: str,
    base_ref: str = "",
    head_ref: str = "",
) -> dict[str, bool]:
    """Return the tier decisions. `files=None` means the diff is unknown (fail open)."""
    everything = {name: True for name in OUTPUTS}
    everything["docs_only"] = False

    if event_name != "pull_request":
        return everything  # master pushes, nightly schedule, manual runs
    if files is None or head_ref.startswith(COORDINATOR_REVIEW_PREFIX):
        return everything

    docs_only = bool(files) and all(DOC_ONLY.match(path) for path in files)
    if docs_only:
        return {
            "docs_only": True,
            "run_js": True,
            "run_python": False,
            "run_security": False,
            "run_db_light": False,
            "run_typegen": False,
            "run_heavy": False,
            "run_perf": False,
        }

    infra = _any(INFRA, files)
    if infra:
        return everything

    frontend = _any(FRONTEND, files)
    web = _any(WEB, files)
    api = _any(API, files)
    db = _any(DB, files)
    heavy_db = _any(HEAVY_DB, files)
    money = _any(MONEY, files)
    to_master = base_ref == "master"
    backend = api or db  # anything that can change DB, money or API behaviour

    # A change set that matches no known category is unclassified: run everything.
    if not (frontend or backend):
        return everything

    run_db_light = heavy_db
    run_typegen = heavy_db and (
        _any(TYPEGEN_INPUTS, files) or db or (api and to_master)
    )
    run_heavy = backend and (to_master or money)
    run_perf = web and (to_master or money)
    run_js = True
    run_python = True
    run_security = True
    safe_light = bool(files) and not money and all(
        TEST_ONLY.match(path) or COPY_ONLY.match(path) for path in files
    )
    if safe_light:
        # Test-only / copy-only: no gate that guards shipped behaviour can change.
        # Everything skipped here still runs on master pushes and the nightly run.
        run_security = run_db_light = run_typegen = run_heavy = run_perf = False
    if not money:
        if all(APPS_ONLY.match(f) and not API_READS_FRONTEND.match(f) for f in files):
            run_python = False
        if all(API_ONLY.match(f) for f in files):
            run_js = False

    return {
        "docs_only": False,
        "run_js": run_js,
        "run_python": run_python,
        "run_security": run_security,
        "run_db_light": run_db_light,
        "run_typegen": run_typegen,
        "run_heavy": run_heavy,
        "run_perf": run_perf,
    }


def changed_files(base_sha: str) -> list[str] | None:
    if not re.fullmatch(r"[0-9a-f]{40}", base_sha or ""):
        return None
    try:
        out = subprocess.run(
            ["git", "diff", "--name-only", "--no-renames", base_sha, "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    except (subprocess.CalledProcessError, OSError):
        return None
    return [line for line in out.splitlines() if line]


def lane2_files(files: Iterable[str]) -> list[str]:
    """Files that make a PR lane 2 (money/auth/RLS/migration/CI gate): never batchable."""
    return [f for f in files if INFRA.match(f) or MONEY.match(f) or DB.match(f)]


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--lane2":
        # usage: detect_ci_scope.py --lane2 < file-list ; prints offending files, exit 1 if any
        bad = lane2_files(line.strip() for line in sys.stdin if line.strip())
        print("\n".join(bad))
        return 1 if bad else 0
    event = os.environ.get("EVENT_NAME", "")
    files = changed_files(os.environ.get("BASE_SHA", "")) if event == "pull_request" else []
    result = classify(
        files,
        event_name=event,
        base_ref=os.environ.get("BASE_REF", ""),
        head_ref=os.environ.get("HEAD_REF", ""),
    )
    lines = [f"{name}={'true' if result[name] else 'false'}" for name in OUTPUTS]
    print(f"event={event} base_ref={os.environ.get('BASE_REF', '')!r}")
    print(f"changed files: {'unknown (fail open)' if files is None else len(files)}")
    for key in ("FILTER_API", "FILTER_DB", "FILTER_WEB", "FILTER_DOCS"):
        if os.environ.get(key):
            print(f"{key.lower()}={os.environ[key]!r}")
    for line in lines:
        print(line)
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
