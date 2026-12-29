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
    whose version AND applied statements (``schema_migrations.statements``, see ``matches_applied``)
    are already recorded on staging, so a migration edited after
    its staging push no longer passes;
  * it carries ``staging-pushed`` applied by King himself (same actor and freshness rules as the
    Review verdict gate: stale after a new head, ignored when applied by a GitHub App).
Anything else (unrecorded or edited/renamed/removed migration, DB unreachable, secret missing, URL
not staging-only) FAILS closed. Prod is never contacted: the URL must name the staging project and
must not name prod.

Result: a check run named "Staging migrations" on the head SHA of the Review verdict run.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable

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


# ASCII whitespace only: Postgres treats e.g. a non-breaking space as part of a name.
_SPACE = " \t\r\n\f\v"


def matches_applied(text: str, statements: list[str]) -> bool:
    """True when the file is exactly the statements staging applied, joined by semicolons.

    The Supabase CLI stores each statement without its closing semicolon and outer whitespace
    (leading comments stay with the statement). So each must appear in order, byte for byte (CRLF
    aside), separated only by whitespace and at least one semicolon. After the last one only
    whitespace, semicolons and line comments may remain. Anything else fails closed.
    """
    rest = text.replace("\r\n", "\n").lstrip(_SPACE)
    if not statements:
        return False
    previous = ""
    for index, statement in enumerate(statements):
        if index:
            # After a line comment the semicolon must start a new line, or it (and the next
            # statement) would be inside the comment.
            comment = "--" in previous.rsplit("\n", 1)[-1]
            pattern = r"[ \t\r\f\v]*\n\s*;[\s;]*" if comment else r"\s*;[\s;]*"
            gap = re.match(pattern, rest, re.ASCII)
            if gap is None:
                return False
            rest = rest[gap.end():]
        wanted = statement.replace("\r\n", "\n")
        if not wanted or not rest.startswith(wanted):
            return False
        rest = rest[len(wanted):]
        previous = wanted
    return re.fullmatch(r"(?:[\s;]|--[^\r\n]*(?:[\r\n]|$))*", rest, re.ASCII) is not None


def migrations_recorded_on_staging(
    changes: list[tuple[str, str, str]],
    recorded: dict[str, list[str]],
    content_of: Callable[[str], str | None],
) -> tuple[bool, str]:
    """True when every database change is an added migration file whose version AND statements
    are already recorded on staging.

    ``changes`` are (status, filename, previous_filename); ``recorded`` maps version to the
    applied statements; ``content_of(path)`` returns the file at the PR head.
    Edited, renamed, removed files, and config.toml / seed.sql are never covered: fail closed.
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
        text = content_of(filename)
        if text is None or not matches_applied(text, recorded[version]):
            return False, (
                f"version {version} is on staging but the file's statements differ from what was "
                "applied (edited since the push, or the CLI stored it differently); use the label"
            )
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


def staging_versions(url: str) -> dict[str, list[str]] | None:
    """{version: applied statements} from staging via the read-only role, or None.

    The URL is passed to psql as an argument only (GitHub masks the secret in logs) and no
    connection detail is printed on errors.
    """
    if STAGING_REF not in url or PROD_REF in url:
        print(f"::warning::{STAGING_DB_ENV} does not name the staging project only; ignored.")
        return None
    try:
        out = subprocess.run(
            ["psql", "-X", "-At", "-v", "ON_ERROR_STOP=1", url, "-c",
             "select version, coalesce(array_to_json(statements)::text, '[]') "
             "from supabase_migrations.schema_migrations"],
            check=True, capture_output=True, text=True, timeout=45,
            env={**os.environ, "PGCONNECT_TIMEOUT": "15"},
        ).stdout
    except (subprocess.SubprocessError, OSError):
        print("::warning::could not read staging's migration list.")
        return None
    return parse_recorded(out)


def parse_recorded(out: str) -> dict[str, list[str]]:
    """Parse ``version|json array`` lines (JSON escapes newlines, so one row per line)."""
    result: dict[str, list[str]] = {}
    # split("\n") only: JSON leaves U+2028 and U+0085 unescaped and splitlines() would cut there.
    for line in out.split("\n"):
        version, separator, payload = line.partition("|")
        if separator:
            result[version.strip()] = [str(item) for item in json.loads(payload) if item is not None]
    return result


def _file_at_head(repo: str, path: str, head_sha: str) -> str | None:
    try:
        return rv._gh(
            "api", "-H", "Accept: application/vnd.github.raw",
            f"repos/{repo}/contents/{path}?ref={head_sha}",
        )
    except subprocess.CalledProcessError:
        return None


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
    if rv.MIGRATION_PREFIX + "<truncated listing>" in files:
        # The files API capped the listing: a hidden database change cannot be inspected, so
        # only King's fresh label can vouch for this head.
        return False, f"#{number}: file listing truncated (3000+ files); needs the '{rv.STAGING_PUSHED}' label."
    url = os.environ.get(STAGING_DB_ENV, "").strip()
    if not url:
        return False, f"#{number}: database files changed, no King label, and no staging DB secret."
    versions = staging_versions(url)
    if versions is None:
        return False, f"#{number}: could not read staging; use the '{rv.STAGING_PUSHED}' label."
    ok, why = migrations_recorded_on_staging(
        _migration_changes(repo, number), versions, lambda path: _file_at_head(repo, path, head_sha)
    )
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
    # The check sits on the commit, so every open PR with this head must pass, not only the ones
    # named by the event (which is also empty for fork PRs).
    found = rv._gh("api", f"repos/{repo}/commits/{head_sha}/pulls", "--jq",
                   '.[]|select(.state=="open")|.number')
    numbers = sorted(set(os.environ.get("PR_NUMBERS", "").split()) | set(found.split()), key=str)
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
