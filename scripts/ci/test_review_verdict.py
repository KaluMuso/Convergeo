"""Unit tests for review_verdict.py (required "Review verdict" check)."""

from __future__ import annotations

import unittest

from review_verdict import APPROVED, CHANGES, approval_is_stale, evaluate


class EvaluateTests(unittest.TestCase):
    def test_no_labels_fails(self) -> None:
        ok, msg = evaluate(set())
        self.assertFalse(ok)
        self.assertIn("No verdict yet", msg)

    def test_approved_passes(self) -> None:
        self.assertTrue(evaluate({APPROVED})[0])

    def test_changes_requested_fails(self) -> None:
        ok, msg = evaluate({CHANGES})
        self.assertFalse(ok)
        self.assertIn("Changes requested", msg)

    def test_changes_requested_wins_over_approved(self) -> None:
        self.assertFalse(evaluate({CHANGES, APPROVED})[0])

    def test_draft_never_passes(self) -> None:
        self.assertFalse(evaluate({APPROVED}, draft=True)[0])

    def test_unrelated_labels_do_not_pass(self) -> None:
        self.assertFalse(evaluate({"qa-1", "post-pilot"})[0])


class StaleApprovalTests(unittest.TestCase):
    RUN = "2026-12-10T10:00:00Z"

    def test_approval_before_push_is_stale(self) -> None:
        self.assertTrue(approval_is_stale("2026-12-10T09:59:59Z", self.RUN))

    def test_approval_after_push_is_kept(self) -> None:
        self.assertFalse(approval_is_stale("2026-12-10T10:00:05Z", self.RUN))

    def test_missing_label_event_is_stale(self) -> None:
        self.assertTrue(approval_is_stale(None, self.RUN))


if __name__ == "__main__":
    unittest.main()
