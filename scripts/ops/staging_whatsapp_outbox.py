#!/usr/bin/env python3
"""Read-only staging inspector for WhatsApp notification outbox + inbound rows.

Usage (needs staging session pooler DSN — never production):

  ENV=staging SUPABASE_URL=https://iyasmrmbcrvlfxpzescb.supabase.co \\
    STAGING_SUPABASE_DB_URL='<session-pooler-dsn>' \\
    uv run --project services/api python3 scripts/ops/staging_whatsapp_outbox.py '<the test phone number>'

Prints masked phone numbers and only the last 6 characters of a WhatsApp message id and a short hash of
the outbox dedupe key (chat-reply keys contain the full message id, which encodes the
recipient's number, so neither ever leaves the database). SELECT-only; refuses
production refs.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parents[2]
API_ROOT = REPO_ROOT / "services" / "api"
sys.path.insert(0, str(API_ROOT))

from app.core.env_guards import (  # noqa: E402
    PROD_SUPABASE_PROJECT_REF,
    STAGING_SUPABASE_PROJECT_REF,
    StagingIsolationError,
    assert_staging_project_target,
    extract_supabase_project_ref,
)

PHONE_DIGITS_RE = re.compile(r"\D+")
WRITE_SQL_RE = re.compile(
    r"^\s*(insert|update|delete|merge|truncate|create|alter|drop|grant|revoke|call|do)\b",
    re.IGNORECASE,
)

# Only these short codes are ever printed as an outbox error reason. Anything else (provider
# error text, phone numbers, tokens) is replaced with "other" so the report cannot leak it.
ALLOWED_ERROR_REASONS = frozenset(
    {
        "suppressed",
        "marketing_opt_out",
        "marketing_consent_unknown",
        "topic_unsubscribed",
        "whatsapp_no_opt_in_email_opt_out",
        "whatsapp_unavailable_email_opt_out",
        "sent",
        "delivered",
        "read",
        "failed",
        "accepted",
        "rate_limited",
        "template_not_approved",
        "recipient_not_opted_in",
        "no_adapter",
    }
)
_NUMERIC_CODE_RE = re.compile(r"^\d{3,7}$")


def safe_error_reason(value: object) -> str | None:
    """Return an allowlisted code (or a bare numeric provider code), else ``"other"``."""
    if value is None or value == "":
        return None
    text = str(value).strip().lower()
    if text in ALLOWED_ERROR_REASONS:
        return text
    if _NUMERIC_CODE_RE.match(text):
        return text
    return "other"


OUTBOX_SQL = """
select
  id::text,
  left(md5(dedupe_key), 8) as dedupe_key_hash,
  channel,
  template,
  status,
  attempts,
  coalesce(
    payload->>'suppression_reason',
    nullif(payload->>'delivery_status', ''),
    nullif(payload->>'last_error', ''),
    case when (payload->>'_suppressed')::boolean then 'suppressed' else null end
  ) as error_reason,
  created_at,
  updated_at
from public.notification_outbox
where channel = 'whatsapp'
  and (
    regexp_replace(coalesce(payload->>'phone_e164', ''), '\\D', '', 'g') = %(digits)s
    or regexp_replace(coalesce(payload->>'to', ''), '\\D', '', 'g') = %(digits)s
    or regexp_replace(coalesce(payload->>'phone', ''), '\\D', '', 'g') = %(digits)s
  )
order by created_at desc
limit 50
"""

INBOUND_SQL = """
select
  id::text,
  right(wa_message_id, 6) as wa_message_id_tail,
  message_type,
  intent,
  status,
  received_at,
  auto_replied_at
from public.whatsapp_inbound_messages
where from_phone = %(digits)s
order by received_at desc
limit 50
"""


class StagingWhatsAppOutboxError(RuntimeError):
    """Operator-safe failure; never embed secrets or raw phone numbers."""


class ReadOnlyConnection(Protocol):
    def execute(
        self, sql: str, params: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]: ...


def normalize_phone_digits(phone: str) -> str:
    digits = PHONE_DIGITS_RE.sub("", phone or "")
    if digits.startswith("0") and len(digits) == 10:
        digits = "260" + digits[1:]
    if not digits:
        raise StagingWhatsAppOutboxError("phone argument is required")
    return digits


def mask_phone_e164(phone: str) -> str:
    """Mask to +260XXXXX1234 (country +260, five X, last four digits)."""
    digits = normalize_phone_digits(phone)
    last4 = digits[-4:] if len(digits) >= 4 else digits
    if digits.startswith("260") and len(digits) >= 8:
        return f"+260XXXXX{last4}"
    prefix = f"+{digits[:3]}" if len(digits) > 6 else "+???"
    return f"{prefix}XXXXX{last4}"


def assert_select_only(sql: str) -> None:
    if WRITE_SQL_RE.search(sql.strip()):
        raise StagingWhatsAppOutboxError("only SELECT statements are permitted")


def resolve_db_url() -> str:
    for key in (
        "STAGING_WHATSAPP_READONLY_DB_URL",
        "STAGING_SUPABASE_DB_URL",
        "SUPABASE_DB_URL",
    ):
        value = os.environ.get(key, "").strip()
        if value:
            return value
    raise StagingWhatsAppOutboxError(
        "missing DB URL: set STAGING_WHATSAPP_READONLY_DB_URL, STAGING_SUPABASE_DB_URL, "
        "or SUPABASE_DB_URL"
    )


def resolve_project_ref() -> str:
    for key in ("SUPABASE_URL", "STAGING_SUPABASE_URL"):
        ref = extract_supabase_project_ref(os.environ.get(key, ""))
        if ref:
            return ref
    ref = extract_supabase_project_ref(resolve_db_url())
    if ref:
        return ref
    raise StagingWhatsAppOutboxError(
        "could not determine Supabase project ref from SUPABASE_URL or DB URL"
    )


def guard_staging_target(*, env: str | None = None) -> str:
    resolved_env = (
        (env if env is not None else os.environ.get("ENV", "")).strip().lower()
    )
    if resolved_env and resolved_env != "staging":
        raise StagingIsolationError(
            f"refusing to run when ENV={resolved_env!r} (expected staging)"
        )
    project_ref = resolve_project_ref()
    assert_staging_project_target(project_ref, require_exact=True)
    if project_ref == PROD_SUPABASE_PROJECT_REF:
        raise StagingIsolationError("refusing production Supabase project ref")
    return project_ref


def _dsn_host(dsn: str) -> str:
    parsed = urlparse(dsn)
    return (parsed.hostname or "").lower()


def guard_dsn_not_production(dsn: str) -> None:
    host = _dsn_host(dsn)
    ref = extract_supabase_project_ref(dsn)
    if ref == PROD_SUPABASE_PROJECT_REF:
        raise StagingIsolationError("DB URL points at production Supabase project")
    if host == f"db.{PROD_SUPABASE_PROJECT_REF}.supabase.co":
        raise StagingIsolationError("DB URL points at production Supabase host")


@dataclass(frozen=True)
class PsycopgReadOnlyConnection:
    dsn: str

    def execute(
        self, sql: str, params: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        assert_select_only(sql)
        import psycopg
        from psycopg.rows import dict_row

        with psycopg.connect(
            self.dsn, connect_timeout=10, row_factory=dict_row
        ) as conn:
            conn.execute("set transaction read only")
            conn.execute("set statement_timeout = '15s'")
            cur = conn.execute(sql, params or {})
            rows = cur.fetchall()
        return [dict(row) for row in rows]


def fetch_outbox(conn: ReadOnlyConnection, *, digits: str) -> list[dict[str, Any]]:
    assert_select_only(OUTBOX_SQL)
    rows = conn.execute(OUTBOX_SQL, {"digits": digits})
    # Sanitize here so every output path (text and --json) only sees allowlisted codes.
    return [
        {**row, "error_reason": safe_error_reason(row.get("error_reason"))}
        for row in rows
    ]


def fetch_inbound(conn: ReadOnlyConnection, *, digits: str) -> list[dict[str, Any]]:
    assert_select_only(INBOUND_SQL)
    try:
        return conn.execute(INBOUND_SQL, {"digits": digits})
    except Exception as exc:  # noqa: BLE001 — surface operator-safe hint
        message = str(exc).lower()
        if "whatsapp_inbound_messages" in message and (
            "does not exist" in message or "undefined table" in message
        ):
            raise StagingWhatsAppOutboxError(
                "whatsapp_inbound_messages is not present on this database yet "
                "(apply the inbound logging migration on staging first)"
            ) from exc
        raise


def _format_ts(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def render_report(
    *,
    masked_phone: str,
    project_ref: str,
    outbox_rows: list[dict[str, Any]],
    inbound_rows: list[dict[str, Any]],
) -> str:
    lines = [
        f"staging project: {project_ref} (expected {STAGING_SUPABASE_PROJECT_REF})",
        f"recipient (masked): {masked_phone}",
        "",
        f"notification_outbox (whatsapp, last {len(outbox_rows)}):",
    ]
    if not outbox_rows:
        lines.append("  (no rows)")
    for row in outbox_rows:
        lines.append(
            "  - "
            f"template={row.get('template')!s} status={row.get('status')!s} "
            f"attempts={row.get('attempts')!s} "
            f"error_reason={safe_error_reason(row.get('error_reason'))!r} "
            f"dedupe_key_hash={row.get('dedupe_key_hash')!s} "
            f"created_at={_format_ts(row.get('created_at'))} "
            f"updated_at={_format_ts(row.get('updated_at'))}"
        )
    lines.extend(["", f"whatsapp_inbound_messages (last {len(inbound_rows)}):"])
    if not inbound_rows:
        lines.append("  (no rows)")
    for row in inbound_rows:
        lines.append(
            "  - "
            f"id={row.get('id')!s} wa_message_id_tail={row.get('wa_message_id_tail')!s} "
            f"type={row.get('message_type')!s} intent={row.get('intent')!s} "
            f"status={row.get('status')!s} "
            f"received_at={_format_ts(row.get('received_at'))}"
        )
    return "\n".join(lines)


def inspect(
    phone: str,
    *,
    conn: ReadOnlyConnection,
    env: str | None = None,
) -> str:
    digits = normalize_phone_digits(phone)
    project_ref = guard_staging_target(env=env)
    masked = mask_phone_e164(phone)
    outbox_rows = fetch_outbox(conn, digits=digits)
    inbound_rows = fetch_inbound(conn, digits=digits)
    report = render_report(
        masked_phone=masked,
        project_ref=project_ref,
        outbox_rows=outbox_rows,
        inbound_rows=inbound_rows,
    )
    # Paranoid: never print the raw phone if it slipped into row payloads (we don't select payload).
    if digits in report or phone.strip() in report:
        raise StagingWhatsAppOutboxError("internal error: unmasked phone in report")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "phone", help="E.164 or local ZM number to inspect (masked in output)"
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="emit JSON instead of plain text (phone field is masked)",
    )
    args = parser.parse_args(argv)

    try:
        guard_staging_target()
        dsn = resolve_db_url()
        guard_dsn_not_production(dsn)
        conn = PsycopgReadOnlyConnection(dsn)
        masked = mask_phone_e164(args.phone)
        digits = normalize_phone_digits(args.phone)
        project_ref = guard_staging_target()
        outbox_rows = fetch_outbox(conn, digits=digits)
        inbound_rows = fetch_inbound(conn, digits=digits)
        if args.json:
            payload = {
                "masked_phone": masked,
                "project_ref": project_ref,
                "notification_outbox": outbox_rows,
                "whatsapp_inbound_messages": inbound_rows,
            }
            print(json.dumps(payload, indent=2, default=_format_ts))
        else:
            print(
                render_report(
                    masked_phone=masked,
                    project_ref=project_ref,
                    outbox_rows=outbox_rows,
                    inbound_rows=inbound_rows,
                )
            )
    except (StagingWhatsAppOutboxError, StagingIsolationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 — never echo driver text (can contain DSN/host/SQL)
        print(
            f"error: unexpected {type(exc).__name__}; check the DB connection settings "
            "(details withheld on purpose)",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
