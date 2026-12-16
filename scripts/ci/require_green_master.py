#!/usr/bin/env python3
"""Block a production deploy while master CI is red or unproven.

PRs may skip heavy tiers (see detect_ci_scope.py); master pushes and the nightly run
never do. Input: JSON from
`gh api "repos/OWNER/REPO/actions/workflows/ci.yml/runs?branch=master&per_page=50"`
(all statuses) plus the deploy SHA. Rules:
  1. The deploy SHA must have its own master push run of ci.yml, and it must be
     finished and green. Missing, still running, cancelled or red all block.
  2. The newest finished master push/nightly run (cancelled/skipped ignored, so a
     superseded run is not a verdict) must also be green, so a red nightly blocks.
Exit 0 = green, 1 = blocked, 2 = bad input. There is no override flag, by design.
"""

from __future__ import annotations

import json
import sys
from typing import Any

VERDICT_EVENTS = {"push", "schedule"}
NO_VERDICT = {"cancelled", "skipped", "stale"}


def evaluate(runs: list[dict[str, Any]], deploy_sha: str) -> tuple[bool, str]:
    newest_first = sorted(runs, key=lambda r: str(r.get("created_at", "")), reverse=True)
    own = [r for r in newest_first if r.get("event") == "push" and r.get("head_sha") == deploy_sha]
    if not own:
        return False, f"no master CI push run for deploy SHA {deploy_sha[:8]}; refusing to deploy"
    mine = own[0]
    if mine.get("status") != "completed":
        return False, f"CI for deploy SHA {deploy_sha[:8]} is still {mine.get('status')}; wait for it"
    if mine.get("conclusion") != "success":
        return False, f"CI for deploy SHA {deploy_sha[:8]} concluded {mine.get('conclusion')}"
    verdicts = [
        r
        for r in newest_first
        if r.get("event") in VERDICT_EVENTS
        and r.get("status") == "completed"
        and str(r.get("conclusion") or "").lower() not in NO_VERDICT
    ]
    newest = verdicts[0]  # non-empty: `mine` qualifies
    if newest.get("conclusion") != "success":
        return False, (
            f"master CI is red: run {newest.get('id')} ({newest.get('event')}, "
            f"{str(newest.get('head_sha', ''))[:8]}) concluded {newest.get('conclusion')}"
        )
    return True, f"master CI green for {deploy_sha[:8]} (newest verdict run {newest.get('id')})"


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: require_green_master.py <runs.json> <deploy-sha>", file=sys.stderr)
        return 2
    try:
        with open(sys.argv[1], encoding="utf-8") as handle:
            data = json.load(handle)
        runs = data["workflow_runs"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"bad input: {exc}", file=sys.stderr)
        return 2
    ok, message = evaluate(runs, sys.argv[2])
    print(message)
    if not ok:
        print(f"::error::{message}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
