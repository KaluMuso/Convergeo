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
SQL = "alter table t add column a int;\n\ncreate index i on t (a);\n"
# As the Supabase CLI stores them: no closing semicolon, no outer whitespace.
APPLIED = ["alter table t add column a int", "create index i on t (a)"]
REC = {"20261210120000": APPLIED}


def same(_path: str) -> str:
    return SQL


class RecordedTests(unittest.TestCase):
    def test_version_parse(self) -> None:
        self.assertEqual(sm.migration_version(OK), "20261210120000")
        self.assertIsNone(sm.migration_version("supabase/migrations/notes.md"))
        self.assertIsNone(sm.migration_version("supabase/migrations/sub/20261210120000_x.sql"))

    def test_added_and_recorded_passes(self) -> None:
        self.assertTrue(sm.migrations_recorded_on_staging([("added", OK, "")], REC, same)[0])

    def test_not_recorded_fails(self) -> None:
        self.assertFalse(sm.migrations_recorded_on_staging([("added", OK, "")], {"1": ["x"]}, same)[0])

    def test_one_unrecorded_among_many_fails(self) -> None:
        other = "supabase/migrations/20261211000000_b.sql"
        self.assertFalse(
            sm.migrations_recorded_on_staging([("added", OK, ""), ("added", other, "")], REC, same)[0])

    def test_edit_rename_remove_never_covered(self) -> None:
        for status in ("modified", "removed", "renamed", "changed"):
            self.assertFalse(sm.migrations_recorded_on_staging([(status, OK, "")], REC, same)[0])
        self.assertFalse(sm.migrations_recorded_on_staging(
            [("added", OK, "supabase/migrations/20250101000000_old.sql")], REC, same)[0])

    def test_config_and_seed_need_the_label(self) -> None:
        for path in ("supabase/config.toml", "supabase/seed.sql"):
            self.assertFalse(sm.migrations_recorded_on_staging(
                [("added", OK, ""), ("modified", path, "")], REC, same)[0])

    def test_no_database_files_is_not_covered_here(self) -> None:
        self.assertFalse(sm.migrations_recorded_on_staging([("added", "docs/a.md", "")], {"1": ["x"]}, same)[0])

    def test_non_database_files_alongside_are_ignored(self) -> None:
        self.assertTrue(sm.migrations_recorded_on_staging(
            [("added", OK, ""), ("modified", "apps/x.ts", "")], REC, same)[0])

    def test_edited_after_staging_push_fails(self) -> None:
        edited = lambda _p: SQL + "drop table users;"  # noqa: E731
        ok, why = sm.migrations_recorded_on_staging([("added", OK, "")], REC, edited)
        self.assertFalse(ok)
        self.assertIn("differ", why)

    def test_crlf_and_outer_whitespace_still_match(self) -> None:
        crlf = lambda _p: "\r\n" + SQL.replace("\n", "\r\n") + "  \r\n"  # noqa: E731
        self.assertTrue(sm.migrations_recorded_on_staging([("added", OK, "")], REC, crlf)[0])

    def test_comments_stay_with_their_statement(self) -> None:
        text = "-- why\ncreate table x ();\ndo $$\nbegin\n  null;\nend\n$$;\n-- Reversible: drop\n"
        applied = ["-- why\ncreate table x ()", "do $$\nbegin\n  null;\nend\n$$"]
        self.assertTrue(sm.matches_applied(text, applied))

    def test_removed_semicolon_or_extra_sql_fails(self) -> None:
        self.assertFalse(sm.matches_applied(SQL.replace("int;", "int"), APPLIED))
        self.assertFalse(sm.matches_applied(SQL + "drop table t;", APPLIED))
        self.assertFalse(sm.matches_applied(SQL + "-- x\ndrop table t", APPLIED))
        self.assertFalse(sm.matches_applied("drop table t;\n" + SQL, APPLIED))
        self.assertFalse(sm.matches_applied(SQL, APPLIED[:1]))
        self.assertFalse(sm.matches_applied(SQL, []))

    def test_semicolon_moved_into_a_line_comment_fails(self) -> None:
        applied = ["alter table t add a int -- note", "alter table t enable row level security"]
        hidden = "alter table t add a int -- note; alter table t enable row level security;"
        kept = "alter table t add a int -- note\n;\nalter table t enable row level security;"
        self.assertFalse(sm.matches_applied(hidden, applied))
        self.assertTrue(sm.matches_applied(kept, applied))

    def test_only_ascii_whitespace_is_ignored(self) -> None:
        self.assertFalse(sm.matches_applied("drop table foo\u00a0;", ["drop table foo"]))
        self.assertFalse(sm.matches_applied("select 1;\n-- x\rdrop table t;", ["select 1"]))

    def test_parse_recorded_reads_json_rows(self) -> None:
        out = '20261210120000|["select \'a|b\'","-- c\\nselect 2"]\n'
        self.assertEqual(
            sm.parse_recorded(out), {"20261210120000": ["select 'a|b'", "-- c\nselect 2"]})

    def test_string_literal_edit_is_detected(self) -> None:
        a = "alter table t alter column s set default 'not shipped';"
        rec = {"20261210120000": [a.rstrip(";")]}
        b = a.replace("not shipped", "notshipped")
        self.assertFalse(sm.migrations_recorded_on_staging([("added", OK, "")], rec, lambda _p: b)[0])

    def test_inner_whitespace_change_fails_closed(self) -> None:
        reflowed = lambda _p: SQL.replace("add column", "add  column")  # noqa: E731
        self.assertFalse(sm.migrations_recorded_on_staging([("added", OK, "")], REC, reflowed)[0])

    def test_unreadable_file_fails_closed(self) -> None:
        self.assertFalse(
            sm.migrations_recorded_on_staging([("added", OK, "")], REC, lambda _p: None)[0])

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
                mock.patch.object(sm, "_file_at_head", lambda *a: SQL), \
                mock.patch.dict(os.environ, env, clear=False), redirect_stdout(io.StringIO()):
            if not url:
                os.environ.pop(STAGING, None)
            return sm.evaluate_pr("o/r", "7", "abc")

    def test_no_database_files_passes(self) -> None:
        self.assertTrue(self._eval(files="apps/x.ts")[0])

    def test_recorded_migration_passes_without_label(self) -> None:
        self.assertTrue(self._eval(files="db")[0])

    def test_unrecorded_migration_fails(self) -> None:
        self.assertFalse(self._eval(files="db", versions={"2026": ["x"]})[0])

    def test_db_unreachable_fails_closed(self) -> None:
        self.assertFalse(self._eval(files="db", versions=None)[0])

    def test_no_secret_fails_closed(self) -> None:
        self.assertFalse(self._eval(files="db", url="")[0])

    def test_edited_migration_fails_even_if_recorded(self) -> None:
        self.assertFalse(self._eval(files="db", status="modified")[0])

    def test_truncated_listing_never_uses_the_db_path(self) -> None:
        many = "\n".join(f"apps/f{i}.ts" for i in range(3000)) + "\n" + OK
        self.assertFalse(self._eval(files=many)[0])

    def test_truncated_listing_passes_with_king_label(self) -> None:
        many = "\n".join(f"apps/f{i}.ts" for i in range(3000)) + "\n" + OK
        ev = "2026-12-10T10:00:03Z\t166307644\t"
        self.assertTrue(self._eval(files=many, labels="staging-pushed", label_event=ev)[0])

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
        def fake_gh(*a: str) -> str:
            return "" if "/commits/" in " ".join(a) else current

        with mock.patch.object(rv, "_gh", fake_gh), \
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
        # no PR numbers and the head-sha lookup finds none (mock returns the head sha: "abc" is
        # treated as PR number "abc" -> head mismatch -> nothing posted)
        self.assertEqual(self._main(numbers="", current="")[1], [])

    def test_fork_pr_is_looked_up_by_head_sha(self) -> None:
        posted = []
        env = {"REPO": "o/r", "HEAD_SHA": "abc", "PR_NUMBERS": ""}

        def fake_gh(*a: str) -> str:
            return "7" if "/commits/abc/pulls" in " ".join(a) else "abc"

        with mock.patch.object(rv, "_gh", fake_gh), \
                mock.patch.object(sm, "evaluate_pr", lambda *a: (True, "msg")), \
                mock.patch.object(sm, "post_check", lambda *a: posted.append(a)), \
                mock.patch.dict(os.environ, env), redirect_stdout(io.StringIO()):
            sm.main()
        self.assertEqual(len(posted), 1)

    def test_every_open_pr_on_the_head_must_pass(self) -> None:
        posted = []
        env = {"REPO": "o/r", "HEAD_SHA": "abc", "PR_NUMBERS": "8"}

        def fake_gh(*a: str) -> str:
            return "7\n8" if "/commits/abc/pulls" in " ".join(a) else "abc"

        with mock.patch.object(rv, "_gh", fake_gh), \
                mock.patch.object(sm, "evaluate_pr", lambda _r, n, _s: (n == "8", n)), \
                mock.patch.object(sm, "post_check", lambda *a: posted.append(a)), \
                mock.patch.dict(os.environ, env), redirect_stdout(io.StringIO()):
            sm.main()
        self.assertEqual([p[2] for p in posted], [False])

    def test_moved_head_posts_nothing(self) -> None:
        self.assertEqual(self._main(current="def")[1], [])


if __name__ == "__main__":
    unittest.main()
