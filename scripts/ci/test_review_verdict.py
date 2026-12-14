"""Unit tests for review_verdict.py (required "Review verdict" check)."""

from __future__ import annotations

import pathlib
import re
import unittest

from review_verdict import (
    APPROVED,
    CHANGES,
    GATE_CHANGE,
    STAGING_PUSHED,
    approval_is_stale,
    evaluate,
    touches_gate,
    touches_migrations,
)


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


class GateChangeTests(unittest.TestCase):
    def test_gate_edit_without_label_fails_even_when_approved(self) -> None:
        ok, msg = evaluate({APPROVED}, gate_changed=True)
        self.assertFalse(ok)
        self.assertIn(GATE_CHANGE, msg)

    def test_gate_edit_with_king_label_and_approval_passes(self) -> None:
        self.assertTrue(evaluate({APPROVED, GATE_CHANGE}, gate_changed=True)[0])

    def test_king_label_alone_does_not_pass(self) -> None:
        self.assertFalse(evaluate({GATE_CHANGE}, gate_changed=True)[0])

    def test_non_gate_change_is_unaffected(self) -> None:
        self.assertTrue(evaluate({APPROVED}, gate_changed=False)[0])

    def test_touches_gate_paths(self) -> None:
        self.assertTrue(touches_gate([".github/workflows/review-verdict.yml"]))
        self.assertTrue(touches_gate(["scripts/ci/review_verdict.py"]))
        self.assertTrue(touches_gate(["scripts/ci/review_verdict_helpers.py"]))
        self.assertTrue(touches_gate(["scripts/ci/test_review_verdict.py"]) is False)
        self.assertFalse(touches_gate([".github/workflows/ci.yml", "apps/x.ts"]))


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


class MainFlowTests(unittest.TestCase):
    """End-to-end decisions of main() with the gh CLI mocked (push-race cases)."""

    RUN_STARTED = "2026-12-10T10:00:00Z"

    def _run(self, labels: str, labeled_at: str, action: str = "synchronize", files: str = ""):
        import io
        import os
        from contextlib import redirect_stdout
        from unittest import mock

        import review_verdict as rv

        calls: list[tuple[str, ...]] = []

        def fake_gh(*args: str) -> str:
            calls.append(args)
            joined = " ".join(args)
            if "/labels" in joined and "-X" not in args:
                return labels
            if joined.endswith("/events") or "/events" in joined:
                return labeled_at
            if "/pulls/" in joined and joined.endswith("/files") or "/pulls/7/files" in joined:
                return files
            if "/actions/runs/" in joined:
                return '{"run_started_at": "%s"}' % self.RUN_STARTED
            return ""  # DELETE label

        env = {"REPO": "o/r", "PR_NUMBER": "7", "EVENT_ACTION": action,
               "PR_DRAFT": "false", "RUN_ID": "99"}
        with mock.patch.object(rv, "_gh", fake_gh), mock.patch.dict(os.environ, env), \
                redirect_stdout(io.StringIO()):
            rc = rv.main()
        deleted = any("-X" in c and "DELETE" in c for c in calls)
        return rc, deleted

    def test_push_drops_approval_applied_before_the_push(self) -> None:
        rc, deleted = self._run("review-approved", "2026-12-10T09:30:00Z")
        self.assertEqual((rc, deleted), (1, True))

    def test_push_keeps_approval_applied_after_the_push_started(self) -> None:
        rc, deleted = self._run("review-approved", "2026-12-10T10:00:03Z")
        self.assertEqual((rc, deleted), (0, False))

    def test_approval_label_event_exactly_at_run_start_is_kept(self) -> None:
        rc, deleted = self._run("review-approved", self.RUN_STARTED)
        self.assertEqual((rc, deleted), (0, False))

    def test_label_event_never_removes_an_approval(self) -> None:
        rc, deleted = self._run("review-approved", "2026-12-10T09:30:00Z", action="labeled")
        self.assertEqual((rc, deleted), (0, False))

    def test_changes_requested_still_fails_after_a_fresh_approval(self) -> None:
        rc, _ = self._run("review-approved\nchanges-requested", "2026-12-10T10:00:03Z")
        self.assertEqual(rc, 1)

    def test_pr_editing_the_gate_fails_without_king_label(self) -> None:
        rc, _ = self._run("review-approved", "2026-12-10T10:00:03Z",
                          files=".github/workflows/review-verdict.yml")
        self.assertEqual(rc, 1)

    def test_pr_editing_the_gate_passes_with_king_label_and_approval(self) -> None:
        rc, _ = self._run("review-approved\ngate-change-king", "2026-12-10T10:00:03Z",
                          files="scripts/ci/review_verdict.py")
        self.assertEqual(rc, 0)

    def test_renaming_the_gate_script_is_caught_via_previous_filename(self) -> None:
        # the jq output lists both the new name and previous_filename
        rc, _ = self._run("review-approved", "2026-12-10T10:00:03Z",
                          files="scripts/ci/other.py\nscripts/ci/review_verdict.py")
        self.assertEqual(rc, 1)

    def test_truncated_file_listing_fails_closed(self) -> None:
        many = "\n".join(f"apps/f{i}.ts" for i in range(3000))
        rc, _ = self._run("review-approved", "2026-12-10T10:00:03Z", files=many)
        self.assertEqual(rc, 1)


class MigrationGateTests(unittest.TestCase):
    def test_migration_without_label_fails_even_when_approved(self) -> None:
        ok, msg = evaluate({APPROVED}, migrations_changed=True)
        self.assertFalse(ok)
        self.assertIn(STAGING_PUSHED, msg)

    def test_migration_with_label_and_approval_passes(self) -> None:
        self.assertTrue(evaluate({APPROVED, STAGING_PUSHED}, migrations_changed=True)[0])

    def test_staging_pushed_alone_is_not_an_approval(self) -> None:
        self.assertFalse(evaluate({STAGING_PUSHED}, migrations_changed=True)[0])

    def test_label_not_needed_without_migrations(self) -> None:
        self.assertTrue(evaluate({APPROVED})[0])

    def test_changes_requested_still_wins(self) -> None:
        self.assertFalse(evaluate({CHANGES, APPROVED, STAGING_PUSHED}, migrations_changed=True)[0])

    def test_draft_with_label_still_fails(self) -> None:
        self.assertFalse(
            evaluate({APPROVED, STAGING_PUSHED}, draft=True, migrations_changed=True)[0]
        )

    def test_touches_migrations(self) -> None:
        self.assertTrue(touches_migrations(["supabase/migrations/2026_x.sql"]))
        self.assertTrue(touches_migrations(["a.md", "supabase/migrations/sub/y.sql"]))
        self.assertFalse(touches_migrations(["docs/supabase/migrations/x.md", "supabase/seed.sql"]))
        self.assertFalse(touches_migrations([]))

    def test_workflow_reruns_when_label_added_or_removed(self) -> None:
        wf = pathlib.Path(__file__).resolve().parents[2] / ".github/workflows/review-verdict.yml"
        types = re.search(r"types:\s*\[([^\]]*)\]", wf.read_text())
        self.assertIsNotNone(types)
        listed = {t.strip() for t in types.group(1).split(",")}
        self.assertTrue({"labeled", "unlabeled"} <= listed)
