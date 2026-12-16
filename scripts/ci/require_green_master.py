#!/usr/bin/env python3
"""Block a production deploy while master CI is red.

PRs may skip heavy tiers (see detect_ci_scope.py); master pushes and the nightly run
never do. So the newest finished master/nightly CI run is the proof that nothing
skipped on a PR is actually broken. Input: JSON from
`gh api "repos/OWNER/REPO/actions/workflows/ci.yml/runs?branch=master&status=completed&per_page=30"`
plus the deploy SHA. Rules, in order:
  1. Look at completed runs of event push/schedule, newest first, skipping cancelled
     and skipped ones (a superseded push run is not a verdict).
  2. The newest such run must have conclusion "success", else the deploy is blocked.
  3. The deploy SHA's own push run, if it finished, must also be "success".
Exit 0 = green, 1 = blocked, 2 = bad input. There is no override flag, by design.
"""

from __future__ import annotations

import json
import sys
from typing import Any

VERDICT_EVENTS = {"push", "schedule"}
NO_VERDICT = {"cancelled", "skipped", "stale"}


def evaluate(runs: list[dict[str, Any]], deploy_sha: str) -> tuple[bool, str]:
    verdicts = [
        r
        for r in sorted(runs, key=lambda r: str(r.get("created_at", "")), reverse=True)
        if r.get("event") in VERDICT_EVENTS
        and r.get("status") == "completed"
        and str(r.get("conclusion") or "").lower() not in NO_VERDICT
    ]
    if not verdicts:
        return False, "no finished master CI run found; refusing to deploy"
    newest = verdicts[0]
    if newest.get("conclusion") != "success":
        return False, (
            f"master CI is red: run {newest.get('id')} ({newest.get('event')}, "
            f"{str(newest.get('head_sha', ''))[:8]}) concluded {newest.get('conclusion')}"
        )
    for run in verdicts:
        if run.get("head_sha") == deploy_sha and run.get("event") == "push":
            if run.get("conclusion") != "success":
                return False, f"CI for deploy SHA {deploy_sha[:8]} concluded {run.get('conclusion')}"
            break
    return True, f"master CI green (run {newest.get('id')})"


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
