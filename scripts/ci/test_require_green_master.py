"""Tests for require_green_master.py (red master blocks deploys)."""

from __future__ import annotations

import unittest

from require_green_master import evaluate

SHA = "a" * 40


def run(id_, when, conclusion, event="push", sha=SHA, status="completed", branch="master"):
    return {"id": id_, "created_at": when, "conclusion": conclusion, "event": event,
            "head_sha": sha, "status": status, "head_branch": branch}


class RequireGreenMasterTests(unittest.TestCase):
    def test_green_passes(self) -> None:
        self.assertTrue(evaluate([run(1, "2026-12-16T01", "success")], SHA)[0])

    def test_deploy_sha_without_own_run_blocks(self) -> None:
        self.assertFalse(evaluate([run(1, "2026-12-16T01", "success", sha="b" * 40)], SHA)[0])

    def test_deploy_sha_run_in_progress_blocks(self) -> None:
        self.assertFalse(evaluate([run(1, "2026-12-16T01", None, status="in_progress")], SHA)[0])
        self.assertFalse(evaluate([run(1, "2026-12-16T01", None, status="queued")], SHA)[0])

    def test_deploy_sha_cancelled_or_red_blocks(self) -> None:
        for c in ("cancelled", "failure"):
            self.assertFalse(evaluate([run(1, "2026-12-16T01", c)], SHA)[0], c)

    def test_newer_red_master_run_blocks_even_if_own_run_green(self) -> None:
        runs = [run(1, "2026-12-16T01", "success"), run(2, "2026-12-16T02", "failure", sha="b" * 40)]
        self.assertFalse(evaluate(runs, SHA)[0])

    def test_red_nightly_blocks(self) -> None:
        runs = [run(1, "2026-12-16T01", "success"), run(2, "2026-12-16T02", "failure", event="schedule")]
        self.assertFalse(evaluate(runs, SHA)[0])

    def test_newer_cancelled_and_pull_request_runs_are_not_verdicts(self) -> None:
        runs = [run(1, "2026-12-16T01", "success"),
                run(2, "2026-12-16T02", "cancelled", sha="b" * 40),
                run(3, "2026-12-16T03", "failure", event="pull_request"),
                run(4, "2026-12-16T04", None, status="in_progress", sha="c" * 40)]
        self.assertTrue(evaluate(runs, SHA)[0])

    def test_release_pilot_branch_green_run_qualifies(self) -> None:
        runs = [run(1, "2026-12-16T01", "success", branch="release/pilot-1"),
                run(2, "2026-12-16T00", "success", sha="b" * 40)]
        self.assertTrue(evaluate(runs, SHA)[0])

    def test_release_pilot_branch_red_or_running_blocks(self) -> None:
        for conclusion, status in (("failure", "completed"), ("cancelled", "completed"), (None, "in_progress")):
            runs = [run(1, "2026-12-16T01", conclusion, status=status, branch="release/pilot-1"),
                    run(2, "2026-12-16T00", "success", sha="b" * 40)]
            self.assertFalse(evaluate(runs, SHA)[0], conclusion)

    def test_release_branch_still_needs_green_master_verdict(self) -> None:
        runs = [run(1, "2026-12-16T01", "success", branch="release/pilot-1"),
                run(2, "2026-12-16T02", "failure", sha="b" * 40)]
        self.assertFalse(evaluate(runs, SHA)[0])

    def test_release_branch_run_is_never_the_master_verdict(self) -> None:
        # A newer red release-branch run for another SHA must not block a green master deploy.
        runs = [run(1, "2026-12-16T01", "success"),
                run(2, "2026-12-16T02", "failure", sha="b" * 40, branch="release/pilot-1")]
        self.assertTrue(evaluate(runs, SHA)[0])

    def test_other_branches_do_not_qualify(self) -> None:
        for branch in ("feature/x", "claude/x", "release/pilot", "release/pilot-", "release/other-1",
                       "release/pilot-1/../x", "xrelease/pilot-1", "staging", None, ""):
            runs = [run(1, "2026-12-16T01", "success", branch=branch),
                    run(2, "2026-12-16T00", "success", sha="b" * 40)]
            self.assertFalse(evaluate(runs, SHA)[0], branch)

    def test_pull_request_run_of_release_branch_does_not_qualify(self) -> None:
        runs = [run(1, "2026-12-16T01", "success", event="pull_request", branch="release/pilot-1"),
                run(2, "2026-12-16T00", "success", sha="b" * 40)]
        self.assertFalse(evaluate(runs, SHA)[0])

    def test_release_green_with_no_master_verdict_blocks_cleanly(self) -> None:
        ok, msg = evaluate([run(1, "2026-12-16T01", "success", branch="release/pilot-1")], SHA)
        self.assertFalse(ok)
        self.assertIn("no finished master CI verdict", msg)

    def test_main_merges_sha_runs_file(self) -> None:
        import json, subprocess, sys, tempfile, pathlib
        d = pathlib.Path(tempfile.mkdtemp())
        (d / "m.json").write_text(json.dumps({"workflow_runs": [run(2, "2026-12-16T00", "success", sha="b" * 40)]}))
        (d / "s.json").write_text(json.dumps({"workflow_runs": [run(1, "2026-12-16T01", "success", branch="release/pilot-1")]}))
        script = pathlib.Path(__file__).with_name("require_green_master.py")
        ok = subprocess.run([sys.executable, str(script), str(d / "m.json"), SHA, str(d / "s.json")])
        self.assertEqual(ok.returncode, 0)
        no = subprocess.run([sys.executable, str(script), str(d / "m.json"), SHA])
        self.assertEqual(no.returncode, 1)

    def test_no_runs_blocks(self) -> None:
        self.assertFalse(evaluate([], SHA)[0])


if __name__ == "__main__":
    unittest.main()
