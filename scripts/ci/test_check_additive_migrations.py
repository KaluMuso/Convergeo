"""Tests for check_additive_migrations.py (release tripwire)."""

from __future__ import annotations

import unittest

from check_additive_migrations import scan_sql


def rules(sql: str) -> list[str]:
    return [f.rule for f in scan_sql(sql)]


class AdditiveCheckTests(unittest.TestCase):
    def test_additive_changes_pass(self) -> None:
        sql = """
        create table public.t (id uuid primary key, n int not null default 0);
        alter table public.t add column note text;
        create index concurrently if not exists i on public.t (n);
        insert into public.platform_config (key, value) values ('a', '1') on conflict do nothing;
        alter table public.t alter column n set not null, alter column n set default 0;
        """
        self.assertEqual(rules(sql), [])

    def test_drop_column_and_table(self) -> None:
        self.assertEqual(rules("alter table t drop column x;"), ["drop-column"])
        self.assertEqual(rules("drop table public.t;"), ["drop-table"])

    def test_rename(self) -> None:
        self.assertEqual(rules("alter table t rename to u;"), ["rename"])
        self.assertEqual(rules("alter table t rename column a to b;"), ["rename"])

    def test_alter_column_type(self) -> None:
        self.assertEqual(rules("alter table t alter column a type bigint;"), ["alter-column-type"])
        self.assertEqual(rules("alter table t alter column a set data type text;"), ["alter-column-type"])

    def test_truncate_delete_update(self) -> None:
        self.assertEqual(rules("truncate t;"), ["truncate"])
        self.assertEqual(rules("delete from t;"), ["delete-from"])
        self.assertEqual(rules("update t set a = 1;"), ["update-without-where"])
        self.assertEqual(rules("update t set a = 1 where b = 2;"), [])

    def test_set_not_null_needs_default(self) -> None:
        self.assertEqual(rules("alter table t alter column a set not null;"), ["set-not-null-without-default"])

    def test_comments_are_ignored_and_lines_hold(self) -> None:
        sql = "-- drop table x;\n/* drop column y;\n */\nselect 1;\ndrop table z;\n"
        found = scan_sql(sql)
        self.assertEqual([(f.rule, f.line) for f in found], [("drop-table", 5)])

    def test_string_literal_is_ignored(self) -> None:
        self.assertEqual(rules("insert into n (body) values ('please drop table x; truncate');"), [])

    def test_drop_policy_allowed_when_recreated(self) -> None:
        sql = "drop policy if exists p on t;\ncreate policy p on t for select using (true);"
        self.assertEqual(rules(sql), [])
        self.assertEqual(rules("drop policy p on t;"), ["drop-policy"])

    def test_drop_function_allowed_when_recreated(self) -> None:
        sql = "drop function if exists f(int);\ncreate or replace function f(a int) returns int language sql as $$ select a $$;"
        self.assertEqual(rules(sql), [])
        self.assertEqual(rules("drop function f(int);"), ["drop-function"])

    def test_block_comment_cannot_hide_a_drop(self) -> None:
        self.assertEqual(rules("DROP/* why */TABLE public.t;"), ["drop-table"])
        self.assertEqual(rules("DROP--x\nTABLE public.t;"), ["drop-table"])

    def test_update_subquery_where_is_not_an_outer_predicate(self) -> None:
        self.assertEqual(rules("update t set a = (select max(a) from s where s.active);"), ["update-without-where"])
        self.assertEqual(rules("update t set a = (select 1) where id = 1;"), [])

    def test_unrelated_create_does_not_excuse_a_drop(self) -> None:
        sql = "drop policy old_policy on t; create policy other_policy on t using (true);"
        self.assertEqual(rules(sql), ["drop-policy"])
        sql = "drop function old_fn(int); create or replace function other_fn() returns int language sql as $$ select 1 $$;"
        self.assertEqual(rules(sql), ["drop-function"])
        sql = "drop policy p on public.t; create policy p on t using (true);"
        self.assertEqual(rules(sql), [])

    def test_temp_exception_applies_to_every_target(self) -> None:
        self.assertEqual(rules("drop table pg_temp.stage;"), [])
        self.assertEqual(rules("drop table pg_temp.stage, public.orders;"), ["drop-table"])
        self.assertEqual(rules("drop table public.tmp_orders;"), ["drop-table"])

    def test_column_keyword_is_optional(self) -> None:
        self.assertEqual(rules("alter table public.t drop a;"), ["drop-column"])
        self.assertEqual(rules("alter table public.t alter a type bigint;"), ["alter-column-type"])
        self.assertEqual(rules("alter table public.t alter a set not null;"), ["set-not-null-without-default"])
        self.assertEqual(rules("alter table t drop constraint c;"), [])
        self.assertEqual(rules("alter table t alter column a drop not null;"), [])

    def test_with_clause_does_not_hide_mutation(self) -> None:
        self.assertEqual(rules("with ids as (select 1) delete from public.orders;"), ["delete-from"])
        self.assertEqual(rules("with ids as (select 1) update public.orders set status = 'x';"), ["update-without-where"])
        self.assertEqual(rules("with d as (delete from t where a = 1 returning *) select * from d;"), [])
        self.assertEqual(rules("with d as (delete from t returning *) select * from d;"), ["delete-from"])
        self.assertEqual(rules("insert into t values (1) on conflict (id) do update set a = 2;"), [])

    def test_default_must_belong_to_the_same_column(self) -> None:
        sql = "alter table t alter column a set not null, alter column b set default 0;"
        self.assertEqual(rules(sql), ["set-not-null-without-default"])
        sql = "alter table t alter column a set not null, alter column a set default 0;"
        self.assertEqual(rules(sql), [])

    def test_aliased_update_without_as(self) -> None:
        self.assertEqual(rules("update public.orders o set status = 'x';"), ["update-without-where"])
        self.assertEqual(rules("update public.orders as o set status = 'x';"), ["update-without-where"])
        self.assertEqual(rules("update public.orders o set status = 'x' where o.id = 1;"), [])

    def test_do_block_is_scanned_but_function_body_is_not(self) -> None:
        self.assertEqual(rules("do $$ begin alter table public.orders drop column status; end $$;"), ["drop-column"])
        self.assertEqual(rules("do $f$ begin delete from public.orders; end $f$;"), ["delete-from"])
        self.assertEqual(rules("do $$ begin if true then drop table public.t; end if; end $$;"), ["drop-table"])
        self.assertEqual(rules("do $$ begin perform 1; end $$;"), [])

    def test_escape_string_cannot_hide_a_drop(self) -> None:
        self.assertEqual(rules("select E'can\\'t'; drop table public.orders;"), ["drop-table"])
        self.assertEqual(rules("select 'it''s'; drop table public.orders;"), ["drop-table"])

    def test_apostrophe_in_dollar_quote_cannot_hide_a_drop(self) -> None:
        self.assertEqual(rules("select $$can't$$; drop table public.orders;"), ["drop-table"])
        self.assertEqual(rules("select $t$it's$t$; drop table public.orders;"), ["drop-table"])

    def test_nested_block_comments(self) -> None:
        sql = "/* outer /* nested */ don't remove history */ DROP TABLE public.orders;"
        self.assertEqual(rules(sql), ["drop-table"])
        self.assertEqual(rules("/* a /* drop table x; */ drop table y; */ select 1;"), [])

    def test_recreate_inside_function_body_does_not_count(self) -> None:
        sql = (
            "drop policy p on t; create function install() returns void language plpgsql as "
            "$$ begin create policy p on t using (true); end $$;"
        )
        self.assertEqual(rules(sql), ["drop-policy"])

    def test_digit_dollar_tags_and_quoted_identifiers(self) -> None:
        self.assertEqual(rules("do $do1$ begin alter table public.orders drop column status; end $do1$;"), ["drop-column"])
        self.assertEqual(rules("create table public.\"don't\" (id int); drop table public.orders;"), ["drop-table"])
        self.assertEqual(rules("create table \"a\"\"b'\" (id int); drop table public.orders;"), ["drop-table"])

    def test_recreate_must_come_after_the_drop(self) -> None:
        self.assertEqual(rules("create policy p on t using (true); drop policy p on t;"), ["drop-policy"])
        self.assertEqual(rules("drop policy p on t; create policy p on t using (true);"), [])
        sql = "create function f() returns int language sql as $$ select 1 $$; drop function f();"
        self.assertEqual(rules(sql), ["drop-function"])

    def test_quoted_identifier_with_semicolon_or_dollar(self) -> None:
        self.assertEqual(rules('alter table "semi;colon" drop column a;'), ["drop-column"])
        self.assertEqual(rules('create table "cost$tag$" (id int); drop table public.orders;'), ["drop-table"])

    def test_drop_then_recreate_inside_do_block(self) -> None:
        sql = "do $$ begin drop policy if exists p on t; create policy p on t using (true); end $$;"
        self.assertEqual(rules(sql), [])
        sql = "do $$ begin create policy p on t using (true); drop policy p on t; end $$;"
        self.assertEqual(rules(sql), ["drop-policy"])

    def test_function_body_is_not_scanned(self) -> None:
        sql = "create or replace function f() returns void language plpgsql as $$ begin delete from tmp; end $$;"
        self.assertEqual(rules(sql), [])

    def test_multiple_findings_report_file_and_line(self) -> None:
        found = scan_sql("select 1;\nalter table t drop column a;\ntruncate t;", "m.sql")
        self.assertEqual([(f.file, f.line, f.rule) for f in found], [("m.sql", 2, "drop-column"), ("m.sql", 3, "truncate")])

    def test_all_existing_migrations_scan_without_crashing(self) -> None:
        from pathlib import Path

        root = Path(__file__).resolve().parents[2] / "supabase" / "migrations"
        for p in sorted(root.glob("*.sql")):
            scan_sql(p.read_text(encoding="utf-8"), p.name)


class TestRound9(unittest.TestCase):
    def test_dollar_in_identifier_is_not_a_quote(self):
        f = scan_sql("CREATE TABLE cost$tag$ (id int); DROP TABLE public.orders;", "x.sql")
        self.assertTrue(any(x.rule == "drop-table" for x in f))

    def test_keyword_named_quoted_identifier_in_do(self):
        f = scan_sql('DO $$ BEGIN ALTER TABLE "end" DROP COLUMN a; END $$;', "x.sql")
        self.assertTrue(any(x.rule == "drop-column" for x in f))

    def test_update_quoted_identifier_with_spaces(self):
        f = scan_sql("UPDATE \"order items\" SET status = 'closed';", "x.sql")
        self.assertTrue(any(x.rule == "update-without-where" for x in f))
        f = scan_sql("UPDATE public.\"order\"\"s\" o SET a = 1 WHERE o.id = 1;", "x.sql")
        self.assertEqual(f, [])

    def test_quoted_policy_case_is_significant(self):
        f = scan_sql('DROP POLICY "P" ON t; CREATE POLICY p ON t USING (true);', "x.sql")
        self.assertTrue(any(x.rule == "drop-policy" for x in f))
        f = scan_sql('DROP POLICY "p" ON t; CREATE POLICY p ON t USING (true);', "x.sql")
        self.assertEqual(f, [])

    def test_update_inheritance_marker(self):
        f = scan_sql("UPDATE public.orders * SET status = 'closed';", "x.sql")
        self.assertTrue(any(x.rule == "update-without-where" for x in f))


if __name__ == "__main__":
    unittest.main()
