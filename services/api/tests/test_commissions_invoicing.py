"""Commission engine and sequential invoicing tests."""

from __future__ import annotations

import concurrent.futures
import json
import uuid
from collections.abc import Generator
from typing import Any

import pytest
from app.services.commissions.engine import (
    capture_order_commission,
    commission_ngwee_for_line,
    compute_order_commission,
    effective_rate_bps,
)
from app.services.invoicing.allocation import (
    InvoiceAllocationError,
    allocate_and_persist_invoice,
    allocate_invoice_number,
)
from app.services.invoicing.builder import (
    VAT_ENABLED_AT_LAUNCH,
    InvoiceInputLine,
    build_invoice_payload,
    issue_receipt,
    issue_tax_invoice,
)
from app.services.invoicing.vsdc import submit_to_vsdc_stub
from app.services.ledger.engine import account_balance_ngwee, post_transaction
from app.services.ledger.templates import LedgerTemplate
from app.services.orders.audit import SqlResult
from tests.rls.conftest import (
    MIGRATIONS_DIR,
    PgConn,
    apply_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)

VENDOR_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
PLATFORM_CASH_ID = "c1000000-0000-0000-0000-000000000001"
ESCROW_ID = "c2000000-0000-0000-0000-000000000002"
COMMISSION_ID = "c3000000-0000-0000-0000-000000000003"
VENDOR_PAYABLE_ID = "c5000000-0000-0000-0000-000000000005"

D4_MATRIX: tuple[tuple[str, int, int, int], ...] = (
    ("electronics", 500, 1_000_000, 50_000),
    ("home", 800, 500_000, 40_000),
    ("fashion_beauty", 1_000, 250_000, 25_000),
    ("services", 1_200, 100_000, 12_000),
    ("event_tickets", 500, 200_000, 10_000),
    ("supplies", 300, 1_000_000, 30_000),
    ("groceries", 500, 80_000, 4_000),
    ("default", 800, 125_000, 10_000),
    ("free_events", 0, 50_000, 0),
)


def _snapshot_line(
    *,
    category_key: str,
    rate_bps: int,
    line_total_ngwee: int,
    wholesale: bool = False,
    listing_id: str | None = None,
) -> dict[str, Any]:
    return {
        "listing_id": listing_id or str(uuid.uuid4()),
        "category_key": category_key,
        "rate_bps": rate_bps,
        "qty": 1,
        "unit_price_ngwee": line_total_ngwee,
        "line_total_ngwee": line_total_ngwee,
        "wholesale": wholesale,
    }


def ensure_idempotency_column(conn: PgConn) -> None:
    result = conn.run(
        """
        SELECT count(*)::text
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'ledger_transactions'
          AND column_name = 'idempotency_key';
        """
    )
    if result.ok and result.rows and result.rows[0] == "0":
        migration = MIGRATIONS_DIR / "0015_ledger_idempotency.sql"
        applied = conn.run_file(migration)
        if not applied.ok:
            raise RuntimeError(f"failed to apply {migration.name}: {applied.error}")


def seed_ledger_accounts(conn: PgConn) -> None:
    script = f"""
BEGIN;
SET LOCAL role service_role;
INSERT INTO public.ledger_accounts (id, kind) VALUES
  ('{PLATFORM_CASH_ID}', 'platform_cash'),
  ('{ESCROW_ID}', 'escrow'),
  ('{COMMISSION_ID}', 'commission_revenue')
ON CONFLICT (id) DO NOTHING;
INSERT INTO public.ledger_accounts (id, kind, vendor_id) VALUES
  ('{VENDOR_PAYABLE_ID}', 'vendor_payable', '{VENDOR_A}')
ON CONFLICT (id) DO NOTHING;
COMMIT;
"""
    result = conn.run_script(script)
    if not result.ok:
        raise RuntimeError(f"ledger account seed failed: {result.error}")


@pytest.fixture(scope="module")
def db() -> Generator[PgConn, None, None]:
    url = resolve_db_url()
    conn = PgConn(url)
    if not conn.run("SELECT 1").ok:
        pytest.skip(f"Postgres not reachable at {url}")
    if not schema_ready(conn):
        conn.run("DROP SCHEMA IF EXISTS public CASCADE")
        conn.run("CREATE SCHEMA public")
        conn.run("DROP SCHEMA IF EXISTS auth CASCADE")
        apply_migrations(conn)
        seed_matrix_fixtures(conn)
    else:
        ensure_idempotency_column(conn)
        seed_matrix_fixtures(conn)
    seed_ledger_accounts(conn)
    yield conn


@pytest.fixture
def db_url_env(db: PgConn) -> Generator[None, None, None]:
    import os

    previous = os.environ.get("SUPABASE_DB_URL")
    os.environ["SUPABASE_DB_URL"] = db.dsn
    yield
    if previous is None:
        os.environ.pop("SUPABASE_DB_URL", None)
    else:
        os.environ["SUPABASE_DB_URL"] = previous


def _insert_order(db: PgConn, order_id: str | None = None) -> str:
    oid = order_id or str(uuid.uuid4())
    cg_id = str(uuid.uuid4())
    customer_id = "11111111-1111-1111-1111-111111111111"
    db.run(
        f"""
        INSERT INTO public.checkout_groups (
          id, customer_id, idempotency_key, subtotal_ngwee, delivery_fee_ngwee, total_ngwee, status
        ) VALUES (
          '{cg_id}', '{customer_id}', 'cg-{cg_id}', 10000, 0, 10000, 'completed'
        ) ON CONFLICT DO NOTHING;
        INSERT INTO public.orders (
          id, checkout_group_id, vendor_id, customer_id, status, fulfilment
        ) VALUES (
          '{oid}', '{cg_id}', '{VENDOR_A}', '{customer_id}', 'placed', 'pickup'
        ) ON CONFLICT DO NOTHING;
        """
    )
    return oid


class TestCommissionMath:
    def test_commission_matrix_d4_categories(self) -> None:
        for category_key, rate_bps, line_total, expected in D4_MATRIX:
            snapshot = {
                "lines": [
                    _snapshot_line(
                        category_key=category_key,
                        rate_bps=rate_bps,
                        line_total_ngwee=line_total,
                    )
                ]
            }
            result = compute_order_commission(snapshot)
            assert result.commission_ngwee == expected, category_key
            assert (
                commission_ngwee_for_line(
                    line_total_ngwee=line_total,
                    rate_bps=rate_bps,
                )
                == expected
            )

    def test_wholesale_flag_never_stacks_on_the_snapshot_rate(self) -> None:
        # Even a snapshot line that carries wholesale=True pays exactly its rate_bps:
        # K20,000 at the published 3% supplies rate = K600; at an 8% category rate = K1,600.
        for category_key, rate_bps, expected in (
            ("supplies", 300, 60_000),
            ("electronics", 800, 160_000),
        ):
            snapshot = {
                "lines": [
                    _snapshot_line(
                        category_key=category_key,
                        rate_bps=rate_bps,
                        line_total_ngwee=2_000_000,
                        wholesale=True,
                    )
                ]
            }
            result = compute_order_commission(snapshot)
            assert (
                effective_rate_bps(
                    base_rate_bps=rate_bps, category_key=category_key, wholesale=True
                )
                == rate_bps
            )
            assert result.lines[0].effective_rate_bps == rate_bps
            assert result.commission_ngwee == expected

    def test_free_events_zero_commission(self) -> None:
        snapshot = {
            "lines": [
                _snapshot_line(
                    category_key="free_events",
                    rate_bps=0,
                    line_total_ngwee=99_999,
                )
            ]
        }
        assert compute_order_commission(snapshot).commission_ngwee == 0

    @pytest.mark.usefixtures("db", "db_url_env")
    def test_snapshot_immune_to_live_rate_change(self, db: PgConn) -> None:
        snapshot = {
            "lines": [
                _snapshot_line(
                    category_key="electronics",
                    rate_bps=500,
                    line_total_ngwee=450_000,
                )
            ]
        }
        before = compute_order_commission(snapshot).commission_ngwee
        db.run(
            "UPDATE public.commission_rates SET rate_bps = 9999 WHERE category_key = 'electronics';"
        )
        after = compute_order_commission(snapshot).commission_ngwee
        assert before == after == 22_500

    def test_multi_line_mixed_rates_integer_exact(self) -> None:
        snapshot = {
            "lines": [
                _snapshot_line(
                    category_key="electronics",
                    rate_bps=500,
                    line_total_ngwee=100_000,
                ),
                _snapshot_line(
                    category_key="fashion_beauty",
                    rate_bps=1_000,
                    line_total_ngwee=50_000,
                ),
            ]
        }
        result = compute_order_commission(snapshot)
        assert result.commission_ngwee == 5_000 + 5_000
        assert result.gross_ngwee == 150_000


@pytest.mark.usefixtures("db", "db_url_env")
class TestCommissionCapture:
    def test_capture_posts_commission_capture_per_line(self, db: PgConn) -> None:
        order_id = _insert_order(db)
        gross = 200_000
        suffix = uuid.uuid4()
        post_transaction(
            idempotency_key=f"fund-{suffix}",
            template=LedgerTemplate.CHARGE_RECEIVED,
            gross_ngwee=gross,
        )
        commission_before = account_balance_ngwee(COMMISSION_ID)
        snapshot = {
            "lines": [
                _snapshot_line(
                    category_key="electronics",
                    rate_bps=500,
                    line_total_ngwee=gross,
                )
            ]
        }
        captured = capture_order_commission(
            order_id=order_id,
            commission_snapshot=snapshot,
            idempotency_key_prefix=f"cap-{suffix}",
        )
        assert captured.commission.commission_ngwee == 10_000
        assert len(captured.posted_transaction_ids) == 1
        assert account_balance_ngwee(COMMISSION_ID) == commission_before - 10_000


@pytest.mark.usefixtures("db", "db_url_env")
class TestInvoicingGapless:
    def test_concurrent_invoice_issuance_gapless_sequence(self, db: PgConn) -> None:
        series = f"GAP-{uuid.uuid4().hex[:8]}"
        workers = 12

        def allocate() -> int:
            return allocate_invoice_number(series)

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
            numbers = list(executor.map(lambda _: allocate(), range(workers)))

        assert len(numbers) == workers
        assert len(set(numbers)) == workers
        assert sorted(numbers) == list(range(1, workers + 1))

        counter = db.run(
            f"SELECT next_no::text FROM public.invoice_counters WHERE series = '{series}';"
        )
        assert counter.ok and counter.rows == [str(workers + 1)]

    def test_receipt_and_tax_invoice_persist_gapless(self, db: PgConn) -> None:
        order_id = _insert_order(db)
        payment_id = str(uuid.uuid4())
        lines = (InvoiceInputLine(description="Phone", qty=1, unit_price_ngwee=450_000),)

        receipt = issue_receipt(order_id=order_id, lines=lines, payment_id=payment_id)
        tax_invoice = issue_tax_invoice(
            order_id=order_id,
            lines=lines,
            seller_tpin="1000000000",
        )

        assert receipt.kind == "receipt"
        assert receipt.invoice_no >= 1
        assert tax_invoice.kind == "invoice"
        assert tax_invoice.invoice_no >= 1
        assert receipt.series != tax_invoice.series

        rows = db.run(
            f"""
            SELECT series, no::text
            FROM public.invoices
            WHERE order_id = '{order_id}'
            ORDER BY series, no;
            """
        )
        assert rows.ok
        persisted = {(parts[0], int(parts[1])) for parts in (r.split("|") for r in rows.rows)}
        assert (receipt.series, receipt.invoice_no) in persisted
        assert (tax_invoice.series, tax_invoice.invoice_no) in persisted

    def _persist_one(self, *, series: str, order_id: str) -> int:
        payload = build_invoice_payload(
            kind="receipt",
            series=series,
            invoice_no=0,
            order_id=order_id,
            lines=(InvoiceInputLine(description="Item", qty=1, unit_price_ngwee=1_000),),
            payment_id=str(uuid.uuid4()),
        )
        return allocate_and_persist_invoice(
            series=series,
            invoice_id=payload.invoice_id,
            order_id=order_id,
            snapshot=payload.to_snapshot(),
            vat_flag=payload.vat_flag,
            vat_ngwee=payload.vat_ngwee,
        )

    def test_failed_persist_leaves_no_gap(self, db: PgConn) -> None:
        """A failed row insert must roll the number back — the series never gaps."""
        series = f"FAIL-{uuid.uuid4().hex[:8]}"
        good_order = _insert_order(db)
        missing_order = str(uuid.uuid4())  # no such order -> invoices.order_id FK fails

        payload = build_invoice_payload(
            kind="receipt",
            series=series,
            invoice_no=0,
            order_id=missing_order,
            lines=(InvoiceInputLine(description="Item", qty=1, unit_price_ngwee=1_000),),
            payment_id=str(uuid.uuid4()),
        )
        with pytest.raises(InvoiceAllocationError):
            allocate_and_persist_invoice(
                series=series,
                invoice_id=payload.invoice_id,
                order_id=missing_order,
                snapshot=payload.to_snapshot(),
                vat_flag=False,
                vat_ngwee=0,
            )

        # The allocate+insert ran in ONE transaction, so the aborted insert also
        # rolled back next_invoice_no: no counter row was ever committed.
        counter = db.run(
            f"SELECT count(*)::text FROM public.invoice_counters WHERE series = '{series}';"
        )
        assert counter.ok and counter.rows == ["0"]

        # The next *successful* invoice reuses number 1 — no hole in the sequence.
        reused = self._persist_one(series=series, order_id=good_order)
        assert reused == 1
        after = db.run(
            f"SELECT next_no::text FROM public.invoice_counters WHERE series = '{series}';"
        )
        assert after.ok and after.rows == ["2"]

    def test_issued_invoices_contiguous_per_series(self, db: PgConn) -> None:
        """Happy path: numbers issued for a series are contiguous 1..count."""
        series = f"SEQ-{uuid.uuid4().hex[:8]}"
        count = 5
        # One order gets one document per series, so contiguous numbers need separate orders.
        order_ids = [_insert_order(db) for _ in range(count)]

        issued = [self._persist_one(series=series, order_id=order_id) for order_id in order_ids]

        assert sorted(issued) == list(range(1, count + 1))
        assert min(issued) == 1
        assert max(issued) == count

        rows = db.run(
            f"SELECT no::text FROM public.invoices WHERE series = '{series}' ORDER BY no;"
        )
        assert rows.ok and rows.rows == [str(n) for n in range(1, count + 1)]

        # A retry for an order that already has its document returns that number and uses none.
        assert self._persist_one(series=series, order_id=order_ids[2]) == issued[2]
        counter = db.run(
            f"SELECT next_no::text FROM public.invoice_counters WHERE series = '{series}';"
        )
        assert counter.ok and counter.rows == [str(count + 1)]

        # The allocated number is stamped into the persisted snapshot too.
        stamped = db.run(
            f"SELECT (snapshot->>'invoice_no') FROM public.invoices "
            f"WHERE series = '{series}' ORDER BY no;"
        )
        assert stamped.ok and stamped.rows == [str(n) for n in range(1, count + 1)]


class TestGaplessTransactionShape:
    """DB-free proof that allocation + insert share one BEGIN…COMMIT transaction."""

    def _snapshot(self) -> dict[str, Any]:
        return build_invoice_payload(
            kind="receipt",
            series="RCP",
            invoice_no=0,
            order_id=str(uuid.uuid4()),
            lines=(InvoiceInputLine(description="Item", qty=1, unit_price_ngwee=1_000),),
        ).to_snapshot()

    def test_allocate_and_insert_are_one_transaction(self, monkeypatch: pytest.MonkeyPatch) -> None:
        captured: dict[str, str] = {}

        def fake_run(script: str) -> SqlResult:
            captured["script"] = script
            return SqlResult(ok=True, rows=["INSERT 0 1", "7"])

        monkeypatch.setattr("app.services.invoicing.allocation.run_sql_script", fake_run)

        allocated = allocate_and_persist_invoice(
            series="RCP",
            invoice_id=str(uuid.uuid4()),
            order_id=str(uuid.uuid4()),
            snapshot=self._snapshot(),
            vat_flag=False,
            vat_ngwee=0,
        )
        # `_last_int` skips the `INSERT 0 1` status tag and reads the echoed number.
        assert allocated == 7

        script = captured["script"]
        assert script.count("BEGIN;") == 1
        assert script.count("COMMIT;") == 1
        assert "public.next_invoice_no" in script
        assert "INSERT INTO public.invoices" in script
        # Allocation is consumed before — and in the same block as — the insert.
        assert script.index("next_invoice_no") < script.index("INSERT INTO public.invoices")
        assert script.index("BEGIN;") < script.index("next_invoice_no")
        assert script.index("INSERT INTO public.invoices") < script.rindex("COMMIT;")

    def test_persist_failure_raises_no_number(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            "app.services.invoicing.allocation.run_sql_script",
            lambda script: SqlResult(ok=False, rows=[], error="insert failed"),
        )
        with pytest.raises(InvoiceAllocationError):
            allocate_and_persist_invoice(
                series="RCP",
                invoice_id=str(uuid.uuid4()),
                order_id=str(uuid.uuid4()),
                snapshot=self._snapshot(),
                vat_flag=False,
                vat_ngwee=0,
            )


class TestInvoicingVatOff:
    def test_vat_off_compliant_non_vat_invoice(self) -> None:
        assert VAT_ENABLED_AT_LAUNCH is False
        payload = build_invoice_payload(
            kind="invoice",
            series="INV-2026",
            invoice_no=42,
            order_id=str(uuid.uuid4()),
            lines=(InvoiceInputLine(description="Chitenge", qty=2, unit_price_ngwee=85_000),),
            seller_tpin="2000000000",
            vat_flag=False,
        )
        assert payload.vat_flag is False
        assert payload.vat_ngwee == 0
        assert payload.total_ngwee == payload.subtotal_ngwee == 170_000
        for line in payload.lines:
            assert line.vat_rate_bps == 0
            assert line.vat_ngwee == 0

        vsdc = submit_to_vsdc_stub(payload.to_snapshot())
        assert vsdc.fiscal_code == "VSDC-STUB-INV-2026-42"
        assert vsdc.submitted is False

    def test_invoice_snapshot_json_serializable(self) -> None:
        payload = build_invoice_payload(
            kind="receipt",
            series="RCP",
            invoice_no=1,
            order_id=str(uuid.uuid4()),
            lines=(InvoiceInputLine(description="Item", qty=1, unit_price_ngwee=1_000),),
        )
        encoded = json.dumps(payload.to_snapshot())
        decoded = json.loads(encoded)
        assert decoded["vat_flag"] is False
        assert decoded["vat_ngwee"] == 0
