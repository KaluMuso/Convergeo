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

    def test_newest_red_blocks_even_if_older_green(self) -> None:
        runs = [run(1, "2026-12-16T01", "success"), run(2, "2026-12-16T02", "failure", sha="b" * 40)]
        self.assertFalse(evaluate(runs, SHA)[0])

    def test_red_nightly_blocks(self) -> None:
        runs = [run(1, "2026-12-16T01", "success"), run(2, "2026-12-16T02", "failure", event="schedule")]
        self.assertFalse(evaluate(runs, SHA)[0])

    def test_cancelled_superseded_run_is_not_a_verdict(self) -> None:
        runs = [run(1, "2026-12-16T01", "success"), run(2, "2026-12-16T02", "cancelled")]
        self.assertTrue(evaluate(runs, SHA)[0])

    def test_pull_request_and_in_progress_runs_ignored(self) -> None:
        runs = [run(1, "2026-12-16T01", "success"),
                run(2, "2026-12-16T02", "failure", event="pull_request"),
                run(3, "2026-12-16T03", None, status="in_progress")]
        self.assertTrue(evaluate(runs, SHA)[0])

    def test_no_runs_blocks(self) -> None:
        self.assertFalse(evaluate([], SHA)[0])

    def test_deploy_sha_own_red_run_blocks(self) -> None:
        runs = [run(2, "2026-12-16T02", "success", sha="b" * 40), run(1, "2026-12-16T01", "failure")]
        self.assertFalse(evaluate(runs, SHA)[0])


if __name__ == "__main__":
    unittest.main()
