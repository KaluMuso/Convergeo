"""Offline safety tests for staging_whatsapp_outbox.py (no live database)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any
from unittest import TestCase, main

SCRIPT = Path(__file__).with_name("staging_whatsapp_outbox.py")
SPEC = importlib.util.spec_from_file_location("staging_whatsapp_outbox", SCRIPT)
mod = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = mod
SPEC.loader.exec_module(mod)


class FakeConnection:
    def __init__(self) -> None:
        self.queries: list[tuple[str, dict[str, Any] | None]] = []

    def execute(
        self, sql: str, params: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        mod.assert_select_only(sql)
        self.queries.append((sql, params))
        if "notification_outbox" in sql:
            return [
                {
                    "id": "row-1",
                    "dedupe_key_hash": "1a2b3c4d",
                    "channel": "whatsapp",
                    "template": "order_confirmed",
                    "status": "sent",
                    "attempts": 1,
                    "error_reason": None,
                    "created_at": "2026-12-19T12:00:00+00:00",
                    "updated_at": "2026-12-19T12:00:01+00:00",
                }
            ]
        if "whatsapp_inbound_messages" in sql:
            return [
                {
                    "id": "in-1",
                    "wa_message_id_tail": "abc123",
                    "message_type": "text",
                    "intent": "other",
                    "status": "open",
                    "received_at": "2026-12-19T12:05:00+00:00",
                    "auto_replied_at": None,
                }
            ]
        raise AssertionError("unexpected SQL in fake")


class StagingWhatsAppOutboxTests(TestCase):
    def test_inbound_sql_uses_only_columns_from_the_inbound_migration(self) -> None:
        """Pins the SELECT to the real table (20261222170000_whatsapp_inbound_messages.sql)."""
        migration = (
            Path(__file__).resolve().parents[2]
            / "supabase"
            / "migrations"
            / "20261222170000_whatsapp_inbound_messages.sql"
        )
        if not migration.exists():  # stacked on a branch that predates the migration
            self.skipTest("inbound migration not on this branch")
        ddl = migration.read_text()
        for column in (
            "wa_message_id",
            "from_phone",
            "message_type",
            "intent",
            "status",
            "received_at",
            "auto_replied_at",
        ):
            self.assertIn(column, ddl)
            self.assertIn(column, mod.INBOUND_SQL)
        for ghost in (
            "provider_message_id",
            "signature_verified",
            "sender_msisdn",
            "from_e164",
        ):
            self.assertNotIn(ghost, mod.INBOUND_SQL)

    def test_unexpected_errors_never_echo_driver_text(self) -> None:
        import contextlib
        import io
        from unittest import mock

        secret = "postgres://user:hunter2@db.example.supabase.co/postgres"
        err = io.StringIO()
        with (
            mock.patch.object(
                mod, "guard_staging_target", side_effect=RuntimeError(secret)
            ),
            contextlib.redirect_stderr(err),
        ):
            code = mod.main(["+260971234567"])
        self.assertEqual(code, 1)
        self.assertNotIn("hunter2", err.getvalue())
        self.assertNotIn("supabase.co", err.getvalue())
        self.assertIn("RuntimeError", err.getvalue())

    def test_mask_phone_e164_style(self) -> None:
        self.assertEqual(mod.mask_phone_e164("+260971234567"), "+260XXXXX4567")
        self.assertEqual(mod.mask_phone_e164("0971234567"), "+260XXXXX4567")

    def test_assert_select_only_blocks_writes(self) -> None:
        for sql in (
            "UPDATE notification_outbox SET status='sent'",
            "INSERT INTO notification_outbox DEFAULT VALUES",
            "DELETE FROM whatsapp_inbound_messages",
        ):
            with self.subTest(sql=sql):
                with self.assertRaises(mod.StagingWhatsAppOutboxError):
                    mod.assert_select_only(sql)

    def test_outbox_query_never_selects_the_raw_dedupe_key(self) -> None:
        """Chat-reply dedupe keys embed the full wamid (which encodes the recipient number)."""
        self.assertIn("left(md5(dedupe_key), 8) as dedupe_key_hash", mod.OUTBOX_SQL)
        self.assertNotRegex(mod.OUTBOX_SQL, r"(?m)^\s*dedupe_key,")
        wamid = "wamid.HBgMMjYwOTcxMjM0NTY3"
        report = mod.render_report(
            masked_phone="+260XXXXX4567",
            project_ref=mod.STAGING_SUPABASE_PROJECT_REF,
            outbox_rows=[{"template": "t", "status": "sent", "attempts": 1,
                          "dedupe_key_hash": "1a2b3c4d", "dedupe_key": f"chat:{wamid}"}],
            inbound_rows=[],
        )
        self.assertNotIn(wamid, report)
        self.assertIn("dedupe_key_hash=1a2b3c4d", report)

    def test_inbound_query_never_selects_the_full_message_id(self) -> None:
        """A WhatsApp message id encodes the recipient's number, so only a 6-char tail is read."""
        self.assertIn("right(wa_message_id, 6)", mod.INBOUND_SQL)
        self.assertNotRegex(mod.INBOUND_SQL, r"(?m)^\s*wa_message_id,")

    def test_inspect_masks_output_and_uses_select_only(self) -> None:
        import os

        fake = FakeConnection()
        old = os.environ.copy()
        os.environ.update(
            {
                "SUPABASE_URL": f"https://{mod.STAGING_SUPABASE_PROJECT_REF}.supabase.co",
            }
        )
        try:
            report = mod.inspect(
                "+260971234567",
                conn=fake,
                env="staging",
            )
        finally:
            os.environ.clear()
            os.environ.update(old)
        self.assertIn("+260XXXXX4567", report)
        self.assertNotIn("971234567", report)
        self.assertIn("wa_message_id_tail=abc123", report)
        self.assertEqual(len(fake.queries), 2)
        for sql, _params in fake.queries:
            self.assertTrue(sql.strip().lower().startswith("select"), sql[:40])


class ProdGuardTests(TestCase):
    def test_guard_staging_target_requires_canonical_ref(self) -> None:
        import os

        env = {
            "ENV": "staging",
            "SUPABASE_URL": f"https://{mod.PROD_SUPABASE_PROJECT_REF}.supabase.co",
        }
        old = os.environ.copy()
        try:
            os.environ.clear()
            os.environ.update(env)
            with self.assertRaises(mod.StagingIsolationError):
                mod.guard_staging_target()
        finally:
            os.environ.clear()
            os.environ.update(old)

    def test_guard_staging_target_accepts_sandbox_ref(self) -> None:
        import os

        env = {
            "ENV": "staging",
            "SUPABASE_URL": f"https://{mod.STAGING_SUPABASE_PROJECT_REF}.supabase.co",
        }
        old = os.environ.copy()
        try:
            os.environ.clear()
            os.environ.update(env)
            ref = mod.guard_staging_target()
            self.assertEqual(ref, mod.STAGING_SUPABASE_PROJECT_REF)
        finally:
            os.environ.clear()
            os.environ.update(old)

    def test_guard_dsn_not_production(self) -> None:
        dsn = (
            f"postgresql://postgres:pass@db.{mod.PROD_SUPABASE_PROJECT_REF}"
            ".supabase.co:5432/postgres"
        )
        with self.assertRaises(mod.StagingIsolationError):
            mod.guard_dsn_not_production(dsn)

    def test_psycopg_connection_rejects_write_before_connect(self) -> None:
        class ExplodingConnection(mod.PsycopgReadOnlyConnection):
            def execute(
                self, sql: str, params: dict[str, Any] | None = None
            ) -> list[dict[str, Any]]:
                mod.assert_select_only(sql)
                return super().execute(sql, params)

        conn = ExplodingConnection("postgresql://invalid/")
        with self.assertRaises(mod.StagingWhatsAppOutboxError):
            conn.execute("DELETE FROM notification_outbox")


class SafeErrorReasonTests(TestCase):
    def test_allowlisted_and_numeric_codes_pass(self) -> None:
        self.assertEqual(
            mod.safe_error_reason("marketing_opt_out"), "marketing_opt_out"
        )
        self.assertEqual(mod.safe_error_reason("131047"), "131047")
        self.assertIsNone(mod.safe_error_reason(None))

    def test_raw_provider_text_is_never_printed(self) -> None:
        raw = "(#131030) Recipient 260971234567 not in allowed list token=abc123"
        self.assertEqual(mod.safe_error_reason(raw), "other")

    def test_report_masks_raw_last_error(self) -> None:
        raw = "boom 260971234567 secret-token"
        rows = [
            {
                "template": "t",
                "status": "failed",
                "attempts": 1,
                "error_reason": raw,
                "dedupe_key_hash": "k",
                "created_at": None,
                "updated_at": None,
            }
        ]
        report = mod.render_report(
            masked_phone="260****4567",
            project_ref=mod.STAGING_SUPABASE_PROJECT_REF,
            outbox_rows=rows,
            inbound_rows=[],
        )
        self.assertIn("error_reason='other'", report)
        self.assertNotIn("secret-token", report)
        self.assertNotIn("260971234567", report)


class JsonLeakTests(TestCase):
    def test_main_json_never_prints_raw_last_error(self) -> None:
        import contextlib
        import io
        from unittest import mock

        raw = "boom 260971234567 secret-token"

        class Conn:
            def execute(
                self, sql: str, params: dict[str, Any] | None = None
            ) -> list[dict[str, Any]]:
                if "notification_outbox" in sql:
                    return [{"template": "t", "error_reason": raw}]
                return []

        out = io.StringIO()
        with (
            mock.patch.object(mod, "guard_staging_target", return_value="ref"),
            mock.patch.object(mod, "resolve_db_url", return_value="dsn"),
            mock.patch.object(mod, "guard_dsn_not_production"),
            mock.patch.object(mod, "PsycopgReadOnlyConnection", return_value=Conn()),
            contextlib.redirect_stdout(out),
        ):
            code = mod.main(["+260971234567", "--json"])
        self.assertEqual(code, 0)
        self.assertNotIn("secret-token", out.getvalue())
        self.assertNotIn("260971234567", out.getvalue())
        self.assertIn('"other"', out.getvalue())

    def test_fetch_outbox_sanitizes_for_json_output(self) -> None:
        raw = "boom 260971234567 secret-token"

        class Conn:
            def execute(
                self, sql: str, params: dict[str, Any] | None = None
            ) -> list[dict[str, Any]]:
                return [{"template": "t", "error_reason": raw}]

        rows = mod.fetch_outbox(Conn(), digits="260971234567")
        dumped = mod.json.dumps(rows)
        self.assertNotIn("secret-token", dumped)
        self.assertNotIn("260971234567", dumped)
        self.assertEqual(rows[0]["error_reason"], "other")


if __name__ == "__main__":
    main()
