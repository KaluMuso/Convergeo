"""Unit tests for staging_migrations.py (required "Staging migrations" check)."""

from __future__ import annotations

import io
import os
import unittest
from contextlib import redirect_stdout
from unittest import mock

import review_verdict as rv
import staging_migrations as sm

OK = "supabase/migrations/20261210120000_vendor_tpin.sql"
REC = {"20261210120000"}


class RecordedTests(unittest.TestCase):
    def test_version_parse(self) -> None:
        self.assertEqual(sm.migration_version(OK), "20261210120000")
        self.assertIsNone(sm.migration_version("supabase/migrations/notes.md"))
        self.assertIsNone(sm.migration_version("supabase/migrations/sub/20261210120000_x.sql"))

    def test_added_and_recorded_passes(self) -> None:
        self.assertTrue(sm.migrations_recorded_on_staging([("added", OK, "")], REC)[0])

    def test_not_recorded_fails(self) -> None:
        self.assertFalse(sm.migrations_recorded_on_staging([("added", OK, "")], {"1"})[0])

    def test_one_unrecorded_among_many_fails(self) -> None:
        other = "supabase/migrations/20261211000000_b.sql"
        self.assertFalse(
            sm.migrations_recorded_on_staging([("added", OK, ""), ("added", other, "")], REC)[0])

    def test_edit_rename_remove_never_covered(self) -> None:
        for status in ("modified", "removed", "renamed", "changed"):
            self.assertFalse(sm.migrations_recorded_on_staging([(status, OK, "")], REC)[0])
        self.assertFalse(sm.migrations_recorded_on_staging(
            [("added", OK, "supabase/migrations/20250101000000_old.sql")], REC)[0])

    def test_config_and_seed_need_the_label(self) -> None:
        for path in ("supabase/config.toml", "supabase/seed.sql"):
            self.assertFalse(sm.migrations_recorded_on_staging(
                [("added", OK, ""), ("modified", path, "")], REC)[0])

    def test_no_database_files_is_not_covered_here(self) -> None:
        self.assertFalse(sm.migrations_recorded_on_staging([("added", "docs/a.md", "")], {"1"})[0])

    def test_non_database_files_alongside_are_ignored(self) -> None:
        self.assertTrue(sm.migrations_recorded_on_staging(
            [("added", OK, ""), ("modified", "apps/x.ts", "")], REC)[0])

    def test_url_guard_refuses_prod_and_unknown(self) -> None:
        self.assertIsNone(sm.staging_versions("postgresql://u.dpadrlxukcjbewpqympu@h/postgres"))
        self.assertIsNone(sm.staging_versions("postgresql://u@h/postgres"))
        self.assertIsNone(sm.staging_versions(
            "postgresql://u.iyasmrmbcrvlfxpzescb@h/x?o=dpadrlxukcjbewpqympu"))


class EvaluatePrTests(unittest.TestCase):
    """evaluate_pr() with the gh CLI and psql mocked."""

    def _eval(self, files="x", status="added", labels="", label_event=None, versions=REC,
              url="postgresql://gate.iyasmrmbcrvlfxpzescb@h/postgres"):
        path = OK if files == "db" else files

        def fake_gh(*args: str) -> str:
            joined = " ".join(args)
            if "/labels" in joined:
                return labels
            if "/events" in joined:
                return label_event or ""
            if "/pulls/7/files" in joined:
                return f"{status}\t{path}\t" if ".status" in joined else path
            if "/commits/" in joined:
                return "2026-12-10T09:00:00Z"
            if "head_sha=" in joined:
                return "2026-12-10T09:00:01Z"
            return ""

        env = {STAGING: url} if url else {}
        with mock.patch.object(rv, "_gh", fake_gh), \
                mock.patch.object(sm, "staging_versions", lambda u: versions), \
                mock.patch.dict(os.environ, env, clear=False), redirect_stdout(io.StringIO()):
            if not url:
                os.environ.pop(STAGING, None)
            return sm.evaluate_pr("o/r", "7", "abc")

    def test_no_database_files_passes(self) -> None:
        self.assertTrue(self._eval(files="apps/x.ts")[0])

    def test_recorded_migration_passes_without_label(self) -> None:
        self.assertTrue(self._eval(files="db")[0])

    def test_unrecorded_migration_fails(self) -> None:
        self.assertFalse(self._eval(files="db", versions={"2026"})[0])

    def test_db_unreachable_fails_closed(self) -> None:
        self.assertFalse(self._eval(files="db", versions=None)[0])

    def test_no_secret_fails_closed(self) -> None:
        self.assertFalse(self._eval(files="db", url="")[0])

    def test_edited_migration_fails_even_if_recorded(self) -> None:
        self.assertFalse(self._eval(files="db", status="modified")[0])

    def test_king_label_passes_when_db_is_down(self) -> None:
        ev = "2026-12-10T10:00:03Z\t166307644\t"
        self.assertTrue(self._eval(files="db", labels="staging-pushed", label_event=ev,
                                   versions=None, url="")[0])

    def test_app_or_other_actor_label_is_ignored(self) -> None:
        for ev in ("2026-12-10T10:00:03Z\t166307644\tclaude", "2026-12-10T10:00:03Z\t999\t"):
            self.assertFalse(self._eval(files="db", labels="staging-pushed", label_event=ev,
                                        versions=None, url="")[0])

    def test_stale_king_label_is_ignored(self) -> None:
        ev = "2026-12-10T08:00:00Z\t166307644\t"  # before the head existed
        self.assertFalse(self._eval(files="db", labels="staging-pushed", label_event=ev,
                                    versions=None, url="")[0])


STAGING = sm.STAGING_DB_ENV


class MainTests(unittest.TestCase):
    def _main(self, numbers="7", current="abc", ok=True):
        posted = []
        env = {"REPO": "o/r", "HEAD_SHA": "abc", "PR_NUMBERS": numbers}
        with mock.patch.object(rv, "_gh", lambda *a: current), \
                mock.patch.object(sm, "evaluate_pr", lambda *a: (ok, "msg")), \
                mock.patch.object(sm, "post_check", lambda *a: posted.append(a)), \
                mock.patch.dict(os.environ, env), redirect_stdout(io.StringIO()):
            rc = sm.main()
        return rc, posted

    def test_posts_failure(self) -> None:
        rc, posted = self._main(ok=False)
        self.assertEqual((rc, posted[0][2]), (0, False))

    def test_posts_success(self) -> None:
        self.assertTrue(self._main(ok=True)[1][0][2])

    def test_no_pr_posts_nothing(self) -> None:
        self.assertEqual(self._main(numbers="")[1], [])

    def test_moved_head_posts_nothing(self) -> None:
        self.assertEqual(self._main(current="def")[1], [])


if __name__ == "__main__":
    unittest.main()
