"""Finance is emailed once per order when a paid order's refund did not start."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

from app.routers.vendor_orders import _start_vendor_reject_refund
from app.services.notifications.adapters.email import render_email_html
from app.services.orders.refund_owed_alert import (
    REFUND_OWED_TEMPLATE,
    alert_refund_owed,
    refund_owed_alert_sql,
)

ORDER_ID = "11111111-2222-3333-4444-555555555555"


class _Table:
    """Fake table that rejects any column the real schema lacks (orders has no total)."""

    COLUMNS = {
        "order_items": {"qty", "unit_price_ngwee"},
        "orders": {"delivery_fee_ngwee", "coupon_discount_ngwee"},
    }

    def __init__(self, name: str, rows: Any) -> None:
        self.name, self.rows = name, rows

    def select(self, cols: str) -> _Table:
        for col in (c.strip() for c in cols.split(",")):
            assert col in self.COLUMNS[self.name], f"no column {col} on {self.name}"
        return self

    def eq(self, *_: Any) -> _Table:
        return self

    def maybe_single(self) -> _Table:
        return self

    def execute(self) -> Any:
        return SimpleNamespace(data=self.rows)


def _client(total: Any, *, delivery: int = 0, coupon: int = 0) -> MagicMock:
    client = MagicMock()
    items = [] if total is None else [{"qty": 1, "unit_price_ngwee": total}]
    rows = {
        "order_items": items,
        "orders": {"delivery_fee_ngwee": delivery, "coupon_discount_ngwee": coupon},
    }
    client.client.table.side_effect = lambda name: _Table(name, rows[name])
    return client


def test_amount_is_lines_plus_delivery_minus_coupon() -> None:
    from app.services.orders.refund_owed_alert import _order_amount_ngwee

    assert _order_amount_ngwee(_client(5000, delivery=1000, coupon=200), ORDER_ID) == 5800
    assert _order_amount_ngwee(_client(None), ORDER_ID) is None


def test_sql_is_once_per_order_per_admin_and_has_no_contact_details() -> None:
    sql = refund_owed_alert_sql(order_id=ORDER_ID, order_reference="11112222", amount_ngwee=12345)
    assert f"'{REFUND_OWED_TEMPLATE}:' || " in sql
    assert ORDER_ID in sql
    assert "a.user_id::text || ':email'" in sql
    assert "ON CONFLICT (dedupe_key) DO NOTHING" in sql
    assert "finance.operate" in sql
    assert "'amount_ngwee', 12345" in sql
    assert "phone" not in sql.lower()
    # Only an outbox insert: no refund, ledger or payout table is touched.
    for table in ("refunds", "ledger", "payouts"):
        assert f"public.{table}" not in sql


def test_alert_runs_the_sql_with_the_order_amount() -> None:
    with patch("app.services.orders.refund_owed_alert.run_sql_script") as run:
        run.return_value = SimpleNamespace(ok=True, rows=[])
        assert alert_refund_owed(_client(5000), order_id=ORDER_ID) is True
    sql = run.call_args.args[0]
    assert "'amount_ngwee', 5000" in sql
    assert "'order_reference', '11111111'" in sql


def test_alert_never_raises_when_amount_or_database_fails() -> None:
    with patch("app.services.orders.refund_owed_alert.run_sql_script") as run:
        assert alert_refund_owed(_client(None), order_id=ORDER_ID) is False
        run.assert_not_called()
        run.return_value = SimpleNamespace(ok=False, rows=[])
        assert alert_refund_owed(_client(5000), order_id=ORDER_ID) is False
        run.side_effect = RuntimeError("db down")
        assert alert_refund_owed(_client(5000), order_id=ORDER_ID) is False


def test_failed_refund_start_alerts_finance_and_success_does_not() -> None:
    client = MagicMock()
    with (
        patch("app.routers.vendor_orders.resolve_operator_refund_destination") as dest,
        patch("app.routers.vendor_orders.execute_refund") as refund,
        patch("app.routers.vendor_orders.alert_refund_owed") as owed,
    ):
        dest.return_value = ("260971234567", "mtn")
        assert _start_vendor_reject_refund(client, order_id=ORDER_ID) is True
        owed.assert_not_called()
        refund.side_effect = RuntimeError("payouts off")
        assert _start_vendor_reject_refund(client, order_id=ORDER_ID) is False
        owed.assert_called_once_with(client, order_id=ORDER_ID)


def test_email_shows_order_code_and_amount() -> None:
    rendered = render_email_html(
        REFUND_OWED_TEMPLATE,
        payload={"order_reference": "11112222", "order_id": ORDER_ID, "amount_ngwee": 12345},
    )
    text = " ".join(str(part) for part in rendered)
    assert "11112222" in text
    assert "123.45" in text
