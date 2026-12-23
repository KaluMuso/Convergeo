#!/usr/bin/env python3
"""Block a production deploy while master CI is red or unproven.

PRs may skip heavy tiers (see detect_ci_scope.py); master pushes, release/pilot-*
pushes and the nightly run never do. Input: JSON from
`gh api "repos/OWNER/REPO/actions/workflows/ci.yml/runs?branch=master&per_page=50"`
(all statuses), the deploy SHA, and optionally a second JSON from
`.../ci.yml/runs?event=push&head_sha=<sha>` (same SHA, any branch). Rules:
  1. The deploy SHA must have its own push run of ci.yml on branch master or on a
     release/pilot-* branch (no other branch qualifies), and it must be finished and
     green. Missing, still running, cancelled or red all block.
  2. The newest finished master push/nightly run (cancelled/skipped ignored, so a
     superseded run is not a verdict) must also be green, so a red nightly blocks.
     Release-branch runs never count as this verdict, so rule 2 is unchanged.
Exit 0 = green, 1 = blocked, 2 = bad input. There is no override flag, by design.
"""

from __future__ import annotations

import json
import re
import sys
from typing import Any

VERDICT_EVENTS = {"push", "schedule"}
NO_VERDICT = {"cancelled", "skipped", "stale"}
RELEASE_BRANCH = re.compile(r"release/pilot-[A-Za-z0-9._-]+")


def qualifying_branch(branch: object) -> bool:
    """Only master and release/pilot-* branches can prove a deploy SHA."""
    return isinstance(branch, str) and (branch == "master" or RELEASE_BRANCH.fullmatch(branch) is not None)


def evaluate(runs: list[dict[str, Any]], deploy_sha: str) -> tuple[bool, str]:
    newest_first = sorted(runs, key=lambda r: str(r.get("created_at", "")), reverse=True)
    own = [
        r
        for r in newest_first
        if r.get("event") == "push"
        and r.get("head_sha") == deploy_sha
        and qualifying_branch(r.get("head_branch"))
    ]
    if not own:
        return False, (
            f"no master or release/pilot-* CI push run for deploy SHA {deploy_sha[:8]}; refusing to deploy"
        )
    mine = own[0]
    if mine.get("status") != "completed":
        return False, f"CI for deploy SHA {deploy_sha[:8]} is still {mine.get('status')}; wait for it"
    if mine.get("conclusion") != "success":
        return False, f"CI for deploy SHA {deploy_sha[:8]} concluded {mine.get('conclusion')}"
    verdicts = [
        r
        for r in newest_first
        if r.get("event") in VERDICT_EVENTS
        and r.get("head_branch") == "master"
        and r.get("status") == "completed"
        and str(r.get("conclusion") or "").lower() not in NO_VERDICT
    ]
    if not verdicts:
        # A release-branch SHA can qualify without any master verdict on file.
        return False, "no finished master CI verdict found; refusing to deploy"
    newest = verdicts[0]
    if newest.get("conclusion") != "success":
        return False, (
            f"master CI is red: run {newest.get('id')} ({newest.get('event')}, "
            f"{str(newest.get('head_sha', ''))[:8]}) concluded {newest.get('conclusion')}"
        )
    return True, f"master CI green for {deploy_sha[:8]} (newest verdict run {newest.get('id')})"


def main() -> int:
    if len(sys.argv) not in (3, 4):
        print("usage: require_green_master.py <runs.json> <deploy-sha> [<sha-runs.json>]", file=sys.stderr)
        return 2
    try:
        runs: list[dict[str, Any]] = []
        for path in [sys.argv[1], *sys.argv[3:]]:
            with open(path, encoding="utf-8") as handle:
                runs.extend(json.load(handle)["workflow_runs"])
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
