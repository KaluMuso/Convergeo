#!/usr/bin/env python3
"""Required "Review verdict" PR check.

Rules (see docs/ops/review-verdict-check.md):
  * FAIL while the PR carries the label ``changes-requested`` (it wins over everything).
  * PASS only while the PR carries ``review-approved`` and is not a draft.
  * Otherwise FAIL ("no verdict yet").
  * A push (``synchronize``) drops ``review-approved`` so every new head needs a fresh
    verdict. A label applied AFTER this run started is kept, so a reviewer who approves
    the new head right after pushing is not raced.

  * A PR that changes the gate itself (``.github/workflows/review-verdict.yml`` or
    ``scripts/ci/review_verdict*``) FAILS unless it carries ``gate-change-king``
    (only King applies that label).

  * A PR that touches ``supabase/migrations/`` (or ``supabase/config.toml`` /
    ``supabase/seed.sql``) FAILS unless it carries ``staging-pushed`` (King adds it after
    his staging ``supabase db push``). Adding or removing the label re-runs the check (the
    workflow listens to ``labeled``/``unlabeled``). A push drops ``staging-pushed`` the same
    way it drops ``review-approved`` (when the PR touches those files), so each new head
    needs a fresh staging push.
  * ``staging-pushed`` and ``gate-change-king`` only count when the latest ``labeled``
    event for them has actor id King's and no GitHub App (``performed_via_github_app``);
    otherwise they are ignored (fail closed).
  * Alternative to the label: when the secret ``STAGING_MIGRATIONS_RO_DB_URL`` (a read-only
    role on the STAGING database) is available, a migration PR also passes this rule if every
    changed file is a newly ADDED ``supabase/migrations/<14-digit version>_*.sql`` whose version is
    already recorded in staging's ``supabase_migrations.schema_migrations``. Anything else
    (edited/renamed/removed migration, config.toml, seed.sql, DB unreachable, URL not staging)
    falls back to the label. Prod is never contacted.
  * ``review-approved``, ``staging-pushed`` (migration PRs) and ``gate-change-king`` (gate
    PRs) are stale when applied before the moment the head first existed, on EVERY event (so
    a cancelled ``synchronize`` run cannot leave a stale label). That moment is
    max(head commit date, earliest PR run of this workflow for the head SHA, latest
    force-push event, this run's start on ``synchronize``). The commit date can be
    back-dated, so the run record and force-push event back it up; if the commit date or the
    run record is unknown, the labels are treated as stale (fail closed).

Only the standard library and the ``gh`` CLI are used. The workflow uses ``pull_request``
(GitHub restricts ``pull_request_target`` on public repositories) and checks out the BASE
branch's ``scripts/ci`` so the rules run from base, never from the PR's copy.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys

APPROVED = "review-approved"
CHANGES = "changes-requested"
GATE_CHANGE = "gate-change-king"
STAGING_PUSHED = "staging-pushed"
MIGRATION_PREFIX = "supabase/migrations/"
# Other files that change the database and so also need a staging push first.
MIGRATION_PATHS = ("supabase/config.toml", "supabase/seed.sql")
# Only King may apply the King-only labels. Checked on the latest ``labeled`` event: the
# actor's numeric id must be King's AND the event must not be performed via a GitHub App
# (labels added by Claude sessions show actor KaluMuso with performed_via_github_app "claude").
# Residual risk: a personal token of King's still looks like King; the real cure is a
# dedicated machine account for automation.
KING_ID = "166307644"
KING_ONLY_LABELS = (STAGING_PUSHED, GATE_CHANGE)
# Staging-recorded migrations (read-only DB check). The URL must name the staging project and
# must never name prod: anything else is refused and the label rule applies.
STAGING_DB_ENV = "STAGING_MIGRATIONS_RO_DB_URL"
STAGING_REF = "iyasmrmbcrvlfxpzescb"
PROD_REF = "dpadrlxukcjbewpqympu"
MIGRATION_FILE_RE = re.compile(r"supabase/migrations/(\d{14})_[A-Za-z0-9_.-]+\.sql")
GATE_PATHS = (".github/workflows/review-verdict.yml",)
GATE_PREFIXES = ("scripts/ci/review_verdict",)


def touches_gate(files: list[str]) -> bool:
    """True when any changed file is part of the Review verdict gate itself."""
    return any(f in GATE_PATHS or f.startswith(GATE_PREFIXES) for f in files)


def touches_migrations(files: list[str]) -> bool:
    """True when any changed file (incl. rename sources) changes the database schema/config."""
    return any(f.startswith(MIGRATION_PREFIX) or f in MIGRATION_PATHS for f in files)


def migration_version(path: str) -> str | None:
    """The 14-digit version of a well-formed migration path, else None."""
    m = MIGRATION_FILE_RE.fullmatch(path)
    return m.group(1) if m else None


def migrations_recorded_on_staging(
    changes: list[tuple[str, str, str]], recorded: set[str]
) -> tuple[bool, str]:
    """True when every database-touching change in the PR is an added migration file whose
    version is already recorded on staging.

    ``changes`` are (status, filename, previous_filename) from the PR files API. Edited, renamed,
    removed or non-migration database files (config.toml, seed.sql) are never covered: fail closed.
    """
    relevant = [
        c for c in changes
        if c[1].startswith(MIGRATION_PREFIX) or c[1] in MIGRATION_PATHS
        or c[2].startswith(MIGRATION_PREFIX) or c[2] in MIGRATION_PATHS
    ]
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


def evaluate(
    labels: set[str],
    draft: bool = False,
    gate_changed: bool = False,
    migrations_changed: bool = False,
) -> tuple[bool, str]:
    """Return (passes, message) for the labels currently on a PR."""
    if CHANGES in labels:
        return False, f"Changes requested: remove '{CHANGES}' after the fixes are re-reviewed."
    if gate_changed and GATE_CHANGE not in labels:
        return False, (
            "This PR changes the Review verdict gate itself: it needs the "
            f"'{GATE_CHANGE}' label (King only)."
        )
    if migrations_changed and STAGING_PUSHED not in labels:
        return False, (
            f"This PR touches database files ({MIGRATION_PREFIX}, "
            f"{', '.join(MIGRATION_PATHS)}): it needs the '{STAGING_PUSHED}' label, "
            "which King adds after pushing to staging."
        )
    if draft:
        return False, "Draft PR: mark it ready for review before it can get a verdict."
    if APPROVED in labels:
        return True, f"Review verdict: approved ('{APPROVED}' on this head)."
    return False, f"No verdict yet: needs an independent review with '{APPROVED}'."


def approval_is_stale(labeled_at: str | None, run_started_at: str) -> bool:
    """True when the approval was applied before this run started (so it covers an old head).

    Both values are GitHub ISO-8601 UTC timestamps (YYYY-MM-DDTHH:MM:SSZ), which sort
    lexicographically. An approval with no recorded label event is treated as stale.
    """
    if not labeled_at:
        return True
    return labeled_at < run_started_at


def _gh(*args: str) -> str:
    return subprocess.run(
        ["gh", *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def _labels(repo: str, number: str) -> set[str]:
    out = _gh("api", "--paginate", f"repos/{repo}/issues/{number}/labels", "--jq", ".[].name")
    return {line for line in out.splitlines() if line}


MAX_LISTED_FILES = 3000  # the PR files API caps here; at the cap we fail closed


def _changed_files(repo: str, number: str) -> list[str]:
    """Changed paths incl. rename sources (previous_filename), so a rename can't hide a gate edit."""
    out = _gh(
        "api", "--paginate", f"repos/{repo}/pulls/{number}/files",
        "--jq", ".[]|.filename, (.previous_filename // empty)",
    )
    files = [line for line in out.splitlines() if line]
    if len(files) >= MAX_LISTED_FILES:
        # The listing may be truncated: treat as touching the gate (needs King's label).
        files.append(GATE_PATHS[0])
        files.append(MIGRATION_PREFIX + "<truncated listing>")
    return files


def _migration_changes(repo: str, number: str) -> list[tuple[str, str, str]]:
    """(status, filename, previous_filename) for every changed file of the PR."""
    out = _gh(
        "api", "--paginate", f"repos/{repo}/pulls/{number}/files?per_page=100",
        "--jq", '.[]|[.status, .filename, (.previous_filename // "")]|@tsv',
    )
    rows = []
    for line in out.splitlines():
        if line:
            parts = line.split("\t") + ["", ""]
            rows.append((parts[0], parts[1], parts[2]))
    return rows


def _staging_versions(url: str) -> set[str] | None:
    """Versions recorded in staging's schema_migrations via a read-only role, or None.

    Refuses a URL that does not name the staging project or that names prod. The URL is passed to
    psql as an argument only (GitHub masks the secret in logs); errors print no connection details.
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
        print("::warning::could not read staging's migration list; using the label rule.")
        return None
    return {line.strip() for line in out.splitlines() if line.strip()}


def _staging_covers_migrations(repo: str, number: str) -> bool:
    url = os.environ.get(STAGING_DB_ENV, "").strip()
    if not url:
        return False
    versions = _staging_versions(url)
    if versions is None:
        return False
    ok, why = migrations_recorded_on_staging(_migration_changes(repo, number), versions)
    print(f"Staging migration check: {why}.")
    return ok


def _label_events(repo: str, number: str, label: str) -> list[tuple[str, str, str]]:
    """(created_at, actor id, app slug) of every ``labeled`` event for ``label``, in API order
    (chronological, oldest first); the last one is the most recent."""
    out = _gh(
        "api",
        "--paginate",
        f"repos/{repo}/issues/{number}/events",
        "--jq",
        f'.[]|select(.event=="labeled" and .label.name=="{label}")'
        '|[.created_at, ((.actor.id // "")|tostring), (.performed_via_github_app.slug // "")]|@tsv',
    )
    events = []
    for line in out.splitlines():
        if line:
            parts = line.split("\t") + ["", ""]
            events.append((parts[0], parts[1], parts[2]))
    return events


def _label_labeled_at(repo: str, number: str, label: str) -> str | None:
    events = _label_events(repo, number, label)
    return events[-1][0] if events else None


def last_actor_is_king(events: list[tuple[str, str, str]]) -> bool:
    """True when the latest ``labeled`` event is King's own (id match, no GitHub App).

    No event, a different actor, or any GitHub App (e.g. Claude sessions) fails closed.
    """
    if not events:
        return False
    _, actor_id, app_slug = events[-1]
    return actor_id == KING_ID and not app_slug


def head_threshold(
    commit_date: str | None,
    first_run_at: str | None,
    force_pushed_at: str | None,
    run_started_at: str | None,
) -> str | None:
    """Moment the current head first existed: labels applied before it are stale.

    max(head commit's committer date, earliest PR workflow run for this head SHA, latest
    ``head_ref_force_pushed`` event, this run's start on ``synchronize``). The committer date
    alone can be back-dated, so it is only one input. Returns None (= treat every label as
    stale) when the commit date or the run record is unknown: fail closed.
    """
    if not commit_date or not first_run_at:
        return None
    return max(t for t in (commit_date, first_run_at, force_pushed_at, run_started_at) if t)


def _head_commit_date(repo: str, sha: str) -> str | None:
    if not sha:
        return None
    out = _gh("api", f"repos/{repo}/commits/{sha}", "--jq", ".commit.committer.date")
    return out or None


def _first_run_at(repo: str, sha: str) -> str | None:
    """created_at of the earliest ``pull_request`` run of this workflow for the head SHA."""
    if not sha:
        return None
    out = _gh(
        "api", "--paginate",
        f"repos/{repo}/actions/runs?head_sha={sha}&event=pull_request&per_page=100",
        "--jq", f'.workflow_runs[]|select(.path==".github/workflows/review-verdict.yml")'
        "|.created_at",
    )
    times = [line for line in out.splitlines() if line]
    return min(times) if times else None


def _last_force_push_at(repo: str, number: str) -> str | None:
    out = _gh(
        "api", "--paginate", f"repos/{repo}/issues/{number}/timeline?per_page=100",
        "--jq", '.[]|select(.event=="head_ref_force_pushed")|.created_at',
    )
    times = [line for line in out.splitlines() if line]
    return max(times) if times else None


def _drop_label(repo: str, number: str, label: str, labels: set[str], why: str) -> None:
    try:
        _gh("api", "-X", "DELETE", f"repos/{repo}/issues/{number}/labels/{label}")
        print(f"{why}: dropped '{label}'.")
    except subprocess.CalledProcessError as exc:  # read-only token (e.g. Dependabot)
        print(f"::warning::could not remove '{label}' ({exc.stderr.strip()}); "
              "treating it as stale for this run.")
    labels.discard(label)


def main() -> int:
    repo = os.environ["REPO"]
    number = os.environ["PR_NUMBER"]
    action = os.environ.get("EVENT_ACTION", "")
    draft = os.environ.get("PR_DRAFT", "false").lower() == "true"

    labels = _labels(repo, number)
    files = _changed_files(repo, number)
    migrations = touches_migrations(files)

    # King-only labels count only when King himself (not an App, not another account) applied them.
    for label in KING_ONLY_LABELS:
        if label in labels and not last_actor_is_king(_label_events(repo, number, label)):
            labels.discard(label)
            print(f"::warning::'{label}' ignored: not applied by King directly.")

    # Labels that vouch for a specific head go stale when that head changes. Checked on EVERY
    # event (not only synchronize) so a cancelled synchronize run cannot leave a stale label.
    candidates = [APPROVED]
    if migrations:
        candidates.append(STAGING_PUSHED)
    if touches_gate(files):
        candidates.append(GATE_CHANGE)
    present = [label for label in candidates if label in labels]
    if present:
        sha = os.environ.get("PR_HEAD_SHA", "")
        run_started = None
        if action == "synchronize":
            run_started = json.loads(
                _gh("api", f"repos/{repo}/actions/runs/{os.environ['RUN_ID']}")
            )["run_started_at"]
        threshold = head_threshold(
            _head_commit_date(repo, sha),
            _first_run_at(repo, sha),
            _last_force_push_at(repo, number),
            run_started,
        )
        for label in present:
            if threshold is None or approval_is_stale(
                _label_labeled_at(repo, number, label), threshold
            ):
                _drop_label(repo, number, label, labels, "New head")

    needs_label = migrations
    if migrations and STAGING_PUSHED not in labels and _staging_covers_migrations(repo, number):
        needs_label = False
    ok, message = evaluate(labels, draft, touches_gate(files), needs_label)
    print(message)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"### Review verdict\n\n{message}\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
