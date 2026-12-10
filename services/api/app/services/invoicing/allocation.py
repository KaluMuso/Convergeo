"""Gapless invoice number allocation via ``public.next_invoice_no``."""

from __future__ import annotations

import json
from typing import Any

from app.services.orders.audit import run_sql_script, sql_literal


class InvoiceAllocationError(RuntimeError):
    """Failed to allocate a sequential invoice number."""


def allocate_invoice_number(series: str) -> int:
    """Allocate the next gapless invoice number for ``series`` (FOR UPDATE serialized).

    Standalone allocation (no row persisted). Prefer
    :func:`allocate_and_persist_invoice` when issuing an invoice: it consumes the
    number and inserts the row in ONE transaction so a persist failure rolls the
    number back and no gap appears in the series.
    """
    normalized = series.strip()
    if not normalized:
        raise ValueError("series must not be empty")

    series_sql = sql_literal(normalized)
    result = run_sql_script(f"SELECT public.next_invoice_no({series_sql})::text;")
    if not result.ok or not result.rows:
        raise InvoiceAllocationError(
            f"next_invoice_no failed for series {normalized!r}: {result.error}"
        )
    allocated = _last_int(result.rows)
    if allocated is None or allocated < 1:
        raise InvoiceAllocationError(f"invalid invoice number allocated: {allocated}")
    return allocated


def allocate_and_persist_invoice(
    *,
    series: str,
    invoice_id: str,
    order_id: str,
    snapshot: dict[str, Any],
    vat_flag: bool,
    vat_ngwee: int,
) -> int:
    """Allocate the next gapless number AND insert the invoice row in ONE transaction.

    ``SELECT public.next_invoice_no(series)`` and ``INSERT INTO public.invoices``
    run inside a single ``BEGIN … COMMIT`` block on one connection. ``next_invoice_no``
    holds the counter row lock (``SELECT … FOR UPDATE``) for the whole transaction, so
    the number is consumed **iff** the row persists: if the INSERT fails, the statement
    error aborts the transaction before COMMIT and the counter increment rolls back —
    no gap in the series (ZRA gapless requirement).

    The allocated number is stamped into the persisted snapshot's ``invoice_no``
    via ``jsonb_set`` and returned so the caller can rebuild its payload.
    """
    normalized = series.strip()
    if not normalized:
        raise ValueError("series must not be empty")
    if vat_ngwee < 0:
        raise ValueError("vat_ngwee must be non-negative")

    series_sql = sql_literal(normalized)
    # Match on the prefix (RCT / INV / CRN), not the year: a retry across 31 Dec -> 1 Jan
    # must find the already-issued document instead of issuing a second one.
    prefix = normalized.rsplit("-", 1)[0] if "-" in normalized else normalized
    prefix_sql = sql_literal(prefix)
    like_sql = sql_literal(prefix + "-%")
    id_sql = sql_literal(invoice_id)
    order_sql = sql_literal(order_id)
    snapshot_sql = sql_literal(json.dumps(snapshot, separators=(",", ":")))
    vat_flag_sql = "true" if vat_flag else "false"
    # One transaction: consume the number, persist the row, echo the number.
    # ``next_invoice_no`` is evaluated exactly once in a MATERIALIZED CTE (holding
    # its counter-row lock for the whole transaction); the INSERT reuses that number
    # and the trailing SELECT echoes it as a single clean numeric line for parsing.
    # If the INSERT fails, the transaction rolls back and the number is released — no
    # gap in the series (ZRA gapless requirement).
    # Per-(order, series) advisory lock serialises concurrent issuers; the second
    # sees the first's row and returns its number WITHOUT consuming a new one, so a
    # retry or a duplicate hook never issues twice and never leaves a gap.
    script = f"""BEGIN;
SELECT pg_advisory_xact_lock(hashtextextended('invoice:' || {order_sql} || ':' || {prefix_sql}, 0));
WITH existing AS (
  SELECT no FROM public.invoices
  WHERE order_id = {order_sql}::uuid AND series LIKE {like_sql}
  ORDER BY created_at ASC LIMIT 1
),
allocated AS MATERIALIZED (
  SELECT public.next_invoice_no({series_sql})::bigint AS alloc_no
  WHERE NOT EXISTS (SELECT 1 FROM existing)
),
inserted AS (
  INSERT INTO public.invoices (id, series, no, order_id, snapshot, vat_flag, vat_ngwee)
  SELECT
    {id_sql}::uuid,
    {series_sql},
    allocated.alloc_no,
    {order_sql}::uuid,
    jsonb_set({snapshot_sql}::jsonb, '{{invoice_no}}', to_jsonb(allocated.alloc_no)),
    {vat_flag_sql},
    {vat_ngwee}
  FROM allocated
  RETURNING no
)
SELECT no::text FROM inserted UNION ALL SELECT no::text FROM existing;
COMMIT;
"""
    result = run_sql_script(script)
    if not result.ok:
        raise InvoiceAllocationError(
            f"gapless allocate+persist failed for series {normalized!r}: {result.error}"
        )
    allocated = _last_int(result.rows)
    if allocated is None or allocated < 1:
        raise InvoiceAllocationError(f"invalid invoice number allocated: {allocated}")
    return allocated


def _last_int(rows: list[str]) -> int | None:
    """Return the last purely-numeric row, ignoring psql status tags (``INSERT 0 1``)."""
    numeric = [row for row in rows if row.strip().lstrip("-").isdigit()]
    return int(numeric[-1]) if numeric else None
