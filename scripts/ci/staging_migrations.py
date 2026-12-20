#!/usr/bin/env python3
"""Required "Staging migrations" check (runs from MASTER's copy via ``workflow_run``).

Why a second workflow: the secret ``STAGING_MIGRATIONS_RO_DB_URL`` (a read-only role that can
select only ``supabase_migrations.schema_migrations`` on STAGING) must never be reachable from a PR's
code. ``pull_request`` jobs run the PR's workflow file, and ``pull_request_target`` is restricted on
this public repo. A ``workflow_run`` workflow always runs the DEFAULT branch's file, and this script
is checked out from the default branch only. It never checks out or executes PR code; it only reads
PR metadata through the GitHub API.

A PR passes when ANY of:
  * it changes no database files (``supabase/migrations/``, ``supabase/config.toml``,
    ``supabase/seed.sql``);
  * every changed database file is a newly ADDED ``supabase/migrations/<14 digits>_name.sql``
    whose version is already recorded in staging's ``supabase_migrations.schema_migrations``;
  * it carries ``staging-pushed`` applied by King himself (same actor and freshness rules as the
    Review verdict gate: stale after a new head, ignored when applied by a GitHub App).
Anything else (unrecorded or edited/renamed/removed migration, DB unreachable, secret missing, URL
not staging-only) FAILS closed. Prod is never contacted: the URL must name the staging project and
must not name prod.

Result: a check run named "Staging migrations" on the head SHA of the Review verdict run.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys

import review_verdict as rv

CHECK_NAME = "Staging migrations"
STAGING_DB_ENV = "STAGING_MIGRATIONS_RO_DB_URL"
STAGING_REF = "iyasmrmbcrvlfxpzescb"
PROD_REF = "dpadrlxukcjbewpqympu"
MIGRATION_FILE_RE = re.compile(r"supabase/migrations/(\d{14})_[A-Za-z0-9_.-]+\.sql")


def migration_version(path: str) -> str | None:
    m = MIGRATION_FILE_RE.fullmatch(path)
    return m.group(1) if m else None


def _is_db_path(path: str) -> bool:
    return bool(path) and (path.startswith(rv.MIGRATION_PREFIX) or path in rv.MIGRATION_PATHS)


def migrations_recorded_on_staging(
    changes: list[tuple[str, str, str]], recorded: set[str]
) -> tuple[bool, str]:
    """True when every database change is an added migration file already recorded on staging.

    ``changes`` are (status, filename, previous_filename). Edited, renamed, removed files, and
    config.toml / seed.sql are never covered: fail closed.
    """
    relevant = [c for c in changes if _is_db_path(c[1]) or _is_db_path(c[2])]
    if not relevant:
        return False, "no database files in the PR"
    for status, filename, previous in relevant:
        if status != "added" or previous:
            return False, f"'{filename}' is {status}, not a plain new migration file"
        version = migration_version(filename)
        if version is None:
            return False, f"'{filename}' is not a <14-digit version>_name.sql migration"
        if version not in recorded:
            return False, f"version {version} is not recorded on staging yet"
    return True, f"all {len(relevant)} migration file(s) are recorded on staging"


def _migration_changes(repo: str, number: str) -> list[tuple[str, str, str]]:
    out = rv._gh(
        "api", "--paginate", f"repos/{repo}/pulls/{number}/files?per_page=100",
        "--jq", '.[]|[.status, .filename, (.previous_filename // "")]|@tsv',
    )
    rows = []
    for line in out.splitlines():
        if line:
            parts = line.split("\t") + ["", ""]
            rows.append((parts[0], parts[1], parts[2]))
    return rows


def staging_versions(url: str) -> set[str] | None:
    """Versions recorded on staging via the read-only role, or None (unreachable/refused URL).

    The URL is passed to psql as an argument only (GitHub masks the secret in logs) and no
    connection detail is printed on errors.
    """
    if STAGING_REF not in url or PROD_REF in url:
        print(f"::warning::{STAGING_DB_ENV} does not name the staging project only; ignored.")
        return None
    try:
        out = subprocess.run(
            ["psql", "-X", "-At", "-v", "ON_ERROR_STOP=1", url, "-c",
             "select version from supabase_migrations.schema_migrations"],
            check=True, capture_output=True, text=True, timeout=45,
            env={**os.environ, "PGCONNECT_TIMEOUT": "15"},
        ).stdout
    except (subprocess.SubprocessError, OSError):
        print("::warning::could not read staging's migration list.")
        return None
    return {line.strip() for line in out.splitlines() if line.strip()}


def king_label_is_fresh(repo: str, number: str, head_sha: str, labels: set[str]) -> bool:
    """``staging-pushed`` applied by King (no App), after the head first existed."""
    if rv.STAGING_PUSHED not in labels:
        return False
    events = rv._label_events(repo, number, rv.STAGING_PUSHED)
    if not rv.last_actor_is_king(events):
        return False
    threshold = rv.head_threshold(
        rv._head_commit_date(repo, head_sha),
        rv._first_run_at(repo, head_sha),
        rv._last_force_push_at(repo, number),
        None,
    )
    if threshold is None:
        return False
    return not rv.approval_is_stale(events[-1][0], threshold)


def evaluate_pr(repo: str, number: str, head_sha: str) -> tuple[bool, str]:
    files = rv._changed_files(repo, number)
    if not rv.touches_migrations(files):
        return True, f"#{number}: no database files."
    labels = rv._labels(repo, number)
    if king_label_is_fresh(repo, number, head_sha, labels):
        return True, f"#{number}: '{rv.STAGING_PUSHED}' label from King on this head."
    url = os.environ.get(STAGING_DB_ENV, "").strip()
    if not url:
        return False, f"#{number}: database files changed, no King label, and no staging DB secret."
    versions = staging_versions(url)
    if versions is None:
        return False, f"#{number}: could not read staging; use the '{rv.STAGING_PUSHED}' label."
    ok, why = migrations_recorded_on_staging(_migration_changes(repo, number), versions)
    if ok:
        return True, f"#{number}: {why}."
    return False, f"#{number}: {why}. Run scripts/ops/push-staging.ps1 {number}."


def post_check(repo: str, head_sha: str, ok: bool, summary: str) -> None:
    rv._gh(
        "api", "-X", "POST", f"repos/{repo}/check-runs",
        "-f", f"name={CHECK_NAME}", "-f", f"head_sha={head_sha}",
        "-f", "status=completed", "-f", f"conclusion={'success' if ok else 'failure'}",
        "-f", f"output[title]={'Staging has the migrations' if ok else 'Staging push needed'}",
        "-f", f"output[summary]={summary}",
    )


def main() -> int:
    repo = os.environ["REPO"]
    head_sha = os.environ["HEAD_SHA"]
    numbers = os.environ.get("PR_NUMBERS", "").split()
    if not numbers:
        print("No same-repo PR on this run (fork or push); nothing to check.")
        return 0
    results = []
    for number in numbers:
        current = rv._gh("api", f"repos/{repo}/pulls/{number}", "--jq", ".head.sha")
        if current != head_sha:
            print(f"#{number}: head moved to {current[:8]}; a newer run covers it.")
            continue
        results.append(evaluate_pr(repo, number, head_sha))
    if not results:
        return 0
    ok = all(r[0] for r in results)
    summary = "\n".join(r[1] for r in results)
    print(summary)
    post_check(repo, head_sha, ok, summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
