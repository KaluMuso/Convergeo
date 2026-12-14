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

  * A PR that touches ``supabase/migrations/`` FAILS unless it carries ``staging-pushed``
    (King adds it after his staging ``supabase db push``). Adding or removing the label
    re-runs the check (the workflow listens to ``labeled``/``unlabeled``). The label is not
    dropped on a push, so King must remove it if the migration changes after his push.

Only the standard library and the ``gh`` CLI are used. The workflow uses ``pull_request``
(GitHub restricts ``pull_request_target`` on public repositories) and checks out the BASE
branch's ``scripts/ci`` so the rules run from base, never from the PR's copy.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

APPROVED = "review-approved"
CHANGES = "changes-requested"
GATE_CHANGE = "gate-change-king"
STAGING_PUSHED = "staging-pushed"
MIGRATION_PREFIX = "supabase/migrations/"
GATE_PATHS = (".github/workflows/review-verdict.yml",)
GATE_PREFIXES = ("scripts/ci/review_verdict",)


def touches_gate(files: list[str]) -> bool:
    """True when any changed file is part of the Review verdict gate itself."""
    return any(f in GATE_PATHS or f.startswith(GATE_PREFIXES) for f in files)


def touches_migrations(files: list[str]) -> bool:
    """True when any changed file (incl. rename sources) is under supabase/migrations/."""
    return any(f.startswith(MIGRATION_PREFIX) for f in files)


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
            f"This PR touches {MIGRATION_PREFIX}: it needs the '{STAGING_PUSHED}' label, "
            "which King adds after pushing the migration to staging."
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


def _approval_labeled_at(repo: str, number: str) -> str | None:
    out = _gh(
        "api",
        "--paginate",
        f"repos/{repo}/issues/{number}/events",
        "--jq",
        f'.[]|select(.event=="labeled" and .label.name=="{APPROVED}")|.created_at',
    )
    times = [line for line in out.splitlines() if line]
    return max(times) if times else None


def main() -> int:
    repo = os.environ["REPO"]
    number = os.environ["PR_NUMBER"]
    action = os.environ.get("EVENT_ACTION", "")
    draft = os.environ.get("PR_DRAFT", "false").lower() == "true"

    labels = _labels(repo, number)

    if action == "synchronize" and APPROVED in labels:
        run_started = json.loads(
            _gh("api", f"repos/{repo}/actions/runs/{os.environ['RUN_ID']}")
        )["run_started_at"]
        if approval_is_stale(_approval_labeled_at(repo, number), run_started):
            try:
                _gh("api", "-X", "DELETE", f"repos/{repo}/issues/{number}/labels/{APPROVED}")
                labels.discard(APPROVED)
                print(f"New push: dropped '{APPROVED}'; the new head needs a fresh verdict.")
            except subprocess.CalledProcessError as exc:  # read-only token (e.g. Dependabot)
                labels.discard(APPROVED)
                print(f"::warning::could not remove '{APPROVED}' ({exc.stderr.strip()}); "
                      "treating the approval as stale for this run.")

    files = _changed_files(repo, number)
    ok, message = evaluate(labels, draft, touches_gate(files), touches_migrations(files))
    print(message)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"### Review verdict\n\n{message}\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
