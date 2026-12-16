"""Tests for require_green_master.py (red master blocks deploys)."""

from __future__ import annotations

import unittest

from require_green_master import evaluate

SHA = "a" * 40


def run(id_, when, conclusion, event="push", sha=SHA, status="completed"):
    return {"id": id_, "created_at": when, "conclusion": conclusion, "event": event,
            "head_sha": sha, "status": status}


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

    def test_no_runs_blocks(self) -> None:
        self.assertFalse(evaluate([], SHA)[0])


if __name__ == "__main__":
    unittest.main()
