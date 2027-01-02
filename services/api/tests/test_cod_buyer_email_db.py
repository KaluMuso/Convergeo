"""The buyer's "order placed" email is written with a real cash order, and only then (#1613)."""

from __future__ import annotations

import json
from typing import Any

from app.supabase_client import SupabaseServiceClient
from tests.rls.conftest import PgConn
from tests.test_cod_call_alert_db import PRICE, _place
from tests.test_order_creation import (
    CUSTOMER_ID,
    db,  # noqa: F401  (module-scoped fixture reuse)
    db_url_env,  # noqa: F401
    pg_service,  # noqa: F401
)


def _rows(conn: PgConn, order_id: str) -> list[dict[str, Any]]:
    result = conn.run(
        "SELECT row_to_json(n)::text FROM (SELECT channel, status, payload "
        "FROM public.notification_outbox WHERE template = 'order_placed' "
        f"AND payload->>'order_id' = '{order_id}') n;"
    )
    assert result.ok, result.error
    return [json.loads(row) for row in result.rows]


def test_each_cash_order_queues_one_email_for_its_buyer(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    for fulfilment, fee in (("delivery", 1500), ("pickup", 0)):
        order_id = _place(
            db, pg_service, payment_method="cod", fulfilment=fulfilment, delivery_fee=fee
        )
        [row] = _rows(db, order_id)
        assert row["channel"] == "email" and row["status"] == "pending"
        assert row["payload"]["recipient_id"] == CUSTOMER_ID
        assert row["payload"]["total_ngwee"] == PRICE + fee
        assert row["payload"]["fulfilment"] == fulfilment


def test_an_online_paid_order_queues_none(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    order_id = _place(db, pg_service, payment_method="mobile_money", fulfilment="delivery")
    assert _rows(db, order_id) == []
