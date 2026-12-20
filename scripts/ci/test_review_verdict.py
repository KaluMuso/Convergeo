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
    head_threshold,
    last_actor_is_king,
    migration_version,
    migrations_recorded_on_staging,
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

    def _run(self, labels: str, labeled_at: str, action: str = "synchronize", files: str = "",
             head_date: str = "2026-12-10T09:00:00Z", first_run: str = "2026-12-10T09:00:01Z",
             force_pushed: str = "", head_sha: str = "abc"):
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
                return labeled_at if "\t" in labeled_at else f"{labeled_at}\t166307644\t"
            if "/commits/" in joined:
                return head_date
            if "head_sha=" in joined:
                return first_run
            if "/timeline" in joined:
                return force_pushed
            if "/pulls/" in joined and joined.endswith("/files") or "/pulls/7/files" in joined:
                return files
            if "/actions/runs/" in joined:
                return '{"run_started_at": "%s"}' % self.RUN_STARTED
            return ""  # DELETE label

        env = {"REPO": "o/r", "PR_NUMBER": "7", "EVENT_ACTION": action,
               "PR_DRAFT": "false", "RUN_ID": "99",
               "PR_HEAD_SHA": head_sha}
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

    def test_gate_label_from_non_king_is_ignored(self) -> None:
        rc, _ = self._run("review-approved\ngate-change-king", "2026-12-10T10:00:03Z\tsomeone-else",
                          files="scripts/ci/review_verdict.py")
        self.assertEqual(rc, 1)

    def test_staging_pushed_from_non_king_is_ignored(self) -> None:
        rc, _ = self._run("review-approved\nstaging-pushed", "2026-12-10T10:00:03Z\tsomeone-else",
                          files="supabase/migrations/1.sql", action="labeled")
        self.assertEqual(rc, 1)

    def test_migration_pr_passes_with_king_staging_pushed(self) -> None:
        rc, deleted = self._run("review-approved\nstaging-pushed", "2026-12-10T10:00:03Z",
                                files="supabase/migrations/1.sql", action="labeled")
        self.assertEqual((rc, deleted), (0, False))

    def test_push_drops_stale_staging_pushed_on_migration_pr(self) -> None:
        rc, deleted = self._run("review-approved\nstaging-pushed", "2026-12-10T09:30:00Z",
                                files="supabase/migrations/1.sql")
        self.assertEqual((rc, deleted), (1, True))

    def test_push_keeps_staging_pushed_on_non_migration_pr(self) -> None:
        rc, deleted = self._run("review-approved\nstaging-pushed", "2026-12-10T10:00:03Z",
                                files="docs/x.md")
        self.assertEqual((rc, deleted), (0, False))

    def test_staging_pushed_via_app_is_ignored(self) -> None:
        rc, _ = self._run("review-approved\nstaging-pushed",
                          "2026-12-10T10:00:03Z\t166307644\tclaude",
                          files="supabase/migrations/1.sql", action="labeled")
        self.assertEqual(rc, 1)

    def test_stale_label_is_dropped_on_any_action_by_head_commit_date(self) -> None:
        # a cancelled synchronize run must not leave an approval for an older head
        rc, deleted = self._run("review-approved", "2026-12-10T09:00:00Z",
                                action="labeled", head_date="2026-12-10T09:59:00Z")
        self.assertEqual((rc, deleted), (1, True))

    def test_label_after_head_commit_is_kept_on_any_action(self) -> None:
        rc, deleted = self._run("review-approved", "2026-12-10T10:00:03Z",
                                action="labeled", head_date="2026-12-10T09:59:00Z")
        self.assertEqual((rc, deleted), (0, False))

    def test_push_drops_stale_gate_change_label_on_gate_pr(self) -> None:
        rc, deleted = self._run("review-approved\ngate-change-king", "2026-12-10T09:30:00Z",
                                files="scripts/ci/review_verdict.py")
        self.assertEqual((rc, deleted), (1, True))

    def test_backdated_commit_but_run_started_after_label_is_stale(self) -> None:
        # commit date predates the label, but the first run for this SHA started after it
        rc, deleted = self._run("review-approved", "2026-12-10T10:00:03Z", action="labeled",
                                head_date="2026-12-10T09:00:00Z", first_run="2026-12-10T10:05:00Z")
        self.assertEqual((rc, deleted), (1, True))

    def test_no_run_for_head_is_stale(self) -> None:
        rc, deleted = self._run("review-approved", "2026-12-10T10:00:03Z", action="labeled",
                                first_run="")
        self.assertEqual((rc, deleted), (1, True))

    def test_empty_head_sha_is_stale(self) -> None:
        rc, deleted = self._run("review-approved", "2026-12-10T10:00:03Z", action="labeled",
                                head_sha="", head_date="")
        self.assertEqual((rc, deleted), (1, True))

    def test_empty_commit_lookup_is_stale(self) -> None:
        rc, deleted = self._run("review-approved", "2026-12-10T10:00:03Z", action="labeled",
                                head_date="")
        self.assertEqual((rc, deleted), (1, True))

    def test_force_push_after_label_is_stale(self) -> None:
        rc, deleted = self._run("review-approved", "2026-12-10T10:00:03Z", action="labeled",
                                force_pushed="2026-12-10T10:30:00Z")
        self.assertEqual((rc, deleted), (1, True))

    def test_head_threshold_is_the_max_and_fails_closed(self) -> None:
        self.assertEqual(head_threshold("2026-01-01T00:00:00Z", "2026-01-03T00:00:00Z",
                                        "2026-01-02T00:00:00Z", None), "2026-01-03T00:00:00Z")
        self.assertIsNone(head_threshold("", "2026-01-03T00:00:00Z", None, None))
        self.assertIsNone(head_threshold("2026-01-01T00:00:00Z", None, None, None))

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
        self.assertFalse(touches_migrations(["docs/supabase/migrations/x.md", "supabase/functions/a.ts"]))
        self.assertFalse(touches_migrations([]))

    def test_config_and_seed_count_as_migrations(self) -> None:
        self.assertTrue(touches_migrations(["supabase/config.toml"]))
        self.assertTrue(touches_migrations(["supabase/seed.sql"]))
        self.assertFalse(touches_migrations(["apps/x/supabase/config.toml"]))

    def test_only_king_label_actor_counts(self) -> None:
        self.assertTrue(last_actor_is_king([("2026-12-14T10:00:00Z", "166307644", "")]))
        self.assertFalse(last_actor_is_king([("2026-12-14T10:00:00Z", "999", "")]))
        self.assertFalse(last_actor_is_king([]))
        # the most recent event decides
        self.assertFalse(
            last_actor_is_king(
                [("2026-12-14T10:00:00Z", "166307644", ""), ("2026-12-14T11:00:00Z", "999", "")]
            )
        )

    def test_github_app_event_is_not_king_even_with_king_actor_id(self) -> None:
        # labels added by Claude sessions: actor is King, performed via the "claude" app
        self.assertFalse(last_actor_is_king([("2026-12-14T10:00:00Z", "166307644", "claude")]))

    def test_login_lookalike_is_not_enough(self) -> None:
        self.assertFalse(last_actor_is_king([("2026-12-14T10:00:00Z", "KaluMuso", "")]))

    # The gate job sparse-checks-out scripts/ci only, so the workflow file is absent there;
    # this test runs in full checkouts (local, services/api CI) and skips in the gate job.
    @unittest.skipUnless(
        (pathlib.Path(__file__).resolve().parents[2] / ".github/workflows/review-verdict.yml").exists(),
        "workflow file not in the sparse gate checkout",
    )
    def test_workflow_reruns_when_label_added_or_removed(self) -> None:
        wf = pathlib.Path(__file__).resolve().parents[2] / ".github/workflows/review-verdict.yml"
        types = re.search(r"types:\s*\[([^\]]*)\]", wf.read_text())
        self.assertIsNotNone(types)
        listed = {t.strip() for t in types.group(1).split(",")}
        self.assertTrue({"labeled", "unlabeled"} <= listed)


class StagingRecordedTests(unittest.TestCase):
    OK = "supabase/migrations/20261210120000_vendor_tpin.sql"

    def test_version_parse(self) -> None:
        self.assertEqual(migration_version(self.OK), "20261210120000")
        self.assertIsNone(migration_version("supabase/migrations/notes.md"))
        self.assertIsNone(migration_version("supabase/migrations/sub/20261210120000_x.sql"))

    def test_added_and_recorded_passes(self) -> None:
        ok, _ = migrations_recorded_on_staging([("added", self.OK, "")], {"20261210120000"})
        self.assertTrue(ok)

    def test_not_recorded_fails(self) -> None:
        self.assertFalse(migrations_recorded_on_staging([("added", self.OK, "")], {"1"})[0])

    def test_one_unrecorded_among_many_fails(self) -> None:
        other = "supabase/migrations/20261211000000_b.sql"
        changes = [("added", self.OK, ""), ("added", other, "")]
        self.assertFalse(migrations_recorded_on_staging(changes, {"20261210120000"})[0])

    def test_edit_rename_remove_never_covered(self) -> None:
        rec = {"20261210120000"}
        for status in ("modified", "removed", "renamed", "changed"):
            self.assertFalse(migrations_recorded_on_staging([(status, self.OK, "")], rec)[0])
        self.assertFalse(migrations_recorded_on_staging(
            [("added", self.OK, "supabase/migrations/20250101000000_old.sql")], rec)[0])

    def test_config_and_seed_need_the_label(self) -> None:
        rec = {"20261210120000"}
        self.assertFalse(migrations_recorded_on_staging(
            [("added", self.OK, ""), ("modified", "supabase/config.toml", "")], rec)[0])

    def test_pr_without_database_files_is_not_covered(self) -> None:
        self.assertFalse(migrations_recorded_on_staging([("added", "docs/a.md", "")], {"1"})[0])

    def test_non_database_files_alongside_are_ignored(self) -> None:
        ok, _ = migrations_recorded_on_staging(
            [("added", self.OK, ""), ("modified", "apps/x.ts", "")], {"20261210120000"})
        self.assertTrue(ok)


class StagingRecordedFlowTests(unittest.TestCase):
    """main() with the staging DB check mocked: label-free pass, and the fail-closed fallbacks."""

    def _run(self, versions, env_url="postgresql://gate.iyasmrmbcrvlfxpzescb@h/postgres",
             status="added", labels="review-approved"):
        import io
        import os
        from contextlib import redirect_stdout
        from unittest import mock

        import review_verdict as rv

        path = "supabase/migrations/20261210120000_x.sql"

        def fake_gh(*args: str) -> str:
            joined = " ".join(args)
            if "/labels" in joined and "-X" not in args:
                return labels
            if "/events" in joined:
                return "2026-12-10T10:00:03Z\t166307644\t"
            if "/pulls/7/files" in joined:
                return f"{status}\t{path}\t" if "status" in joined else path
            if "/commits/" in joined:
                return "2026-12-10T09:00:00Z"
            if "head_sha=" in joined:
                return "2026-12-10T09:00:01Z"
            return ""

        env = {"REPO": "o/r", "PR_NUMBER": "7", "EVENT_ACTION": "labeled", "PR_DRAFT": "false",
               "RUN_ID": "99", "PR_HEAD_SHA": "abc"}
        if env_url:
            env[rv.STAGING_DB_ENV] = env_url
        with mock.patch.object(rv, "_gh", fake_gh), \
                mock.patch.object(rv, "_staging_versions", lambda url: versions), \
                mock.patch.dict(os.environ, env, clear=False), redirect_stdout(io.StringIO()):
            if not env_url:
                os.environ.pop(rv.STAGING_DB_ENV, None)
            return rv.main()

    def test_recorded_migration_passes_without_label(self) -> None:
        self.assertEqual(self._run({"20261210120000"}), 0)

    def test_unrecorded_migration_fails(self) -> None:
        self.assertEqual(self._run({"20261209000000"}), 1)

    def test_db_unreachable_falls_back_to_label(self) -> None:
        self.assertEqual(self._run(None), 1)

    def test_no_secret_falls_back_to_label(self) -> None:
        self.assertEqual(self._run({"20261210120000"}, env_url=""), 1)

    def test_edited_migration_needs_label_even_if_recorded(self) -> None:
        self.assertEqual(self._run({"20261210120000"}, status="modified"), 1)

    def test_still_needs_review_approval(self) -> None:
        self.assertEqual(self._run({"20261210120000"}, labels=""), 1)

    def test_url_guard_refuses_prod_and_unknown(self) -> None:
        import review_verdict as rv
        self.assertIsNone(rv._staging_versions("postgresql://u.dpadrlxukcjbewpqympu@h/postgres"))
        self.assertIsNone(rv._staging_versions("postgresql://u@h/postgres"))
        self.assertIsNone(rv._staging_versions(
            "postgresql://u.iyasmrmbcrvlfxpzescb@h/x?o=dpadrlxukcjbewpqympu"))
