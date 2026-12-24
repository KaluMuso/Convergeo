"""A new cash delivery order queues one call-alert email per admin who may confirm it.

The shop cannot send a cash order until an admin confirms the customer's phone (#2003),
and nobody was told a call was due. The alert is written in the order's own transaction
and never carries the customer's phone number.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from app.services.notifications.adapters.email import render_email_html
from app.services.orders.cod_call_alert import COD_CALL_TEMPLATE, cod_confirm_call_alert_sql
from app.services.orders.create import (
    CartLineInput,
    VendorFulfilmentInput,
    create_orders_atomic,
    order_display_reference,
)
from app.services.stock.claim import claim_reservation
from app.supabase_client import SupabaseServiceClient
from tests.rls.conftest import PgConn
from tests.test_order_creation import (
    CUSTOMER_ID,
    VENDOR_A,
    _insert_checkout_group,
    _insert_tracked_listing,
    _load_ids,
    db,  # noqa: F401  (module-scoped fixture reuse)
    db_url_env,  # noqa: F401
    pg_service,  # noqa: F401
)

PRICE = 20_000
OPS = "c1000000-0000-0000-0000-0000000000c1"  # logistics.manage only
FINANCE_OP = "c1000000-0000-0000-0000-0000000000c2"  # finance.operate only
READER = "c1000000-0000-0000-0000-0000000000c3"  # finance.read only: cannot confirm


def _seed_operators(conn: PgConn) -> None:
    script = f"""
INSERT INTO auth.users (id) VALUES ('{OPS}'), ('{FINANCE_OP}'), ('{READER}')
  ON CONFLICT DO NOTHING;
INSERT INTO public.admin_roles (key, name, permissions) VALUES
  ('rbac_cod_calls_ops', 'Cod calls ops', ARRAY['logistics.manage']),
  ('rbac_cod_calls_fin', 'Cod calls finance', ARRAY['finance.operate']),
  ('rbac_cod_calls_read', 'Cod calls reader', ARRAY['finance.read'])
  ON CONFLICT (key) DO NOTHING;
INSERT INTO public.user_roles (user_id, role) VALUES
  ('{OPS}', 'rbac_cod_calls_ops'),
  ('{FINANCE_OP}', 'rbac_cod_calls_fin'),
  ('{READER}', 'rbac_cod_calls_read')
  ON CONFLICT DO NOTHING;
"""
    result = conn.run_script(script)
    assert result.ok, result.error


def _admin_ids(conn: PgConn) -> set[str]:
    result = conn.run(
        "SELECT DISTINCT user_id::text FROM public.user_roles ur WHERE "
        "public.has_admin_permission(ur.user_id, 'logistics.manage') "
        "OR public.has_admin_permission(ur.user_id, 'finance.operate');"
    )
    assert result.ok, result.error
    return set(result.rows)


def _place(
    conn: PgConn,
    pg_service: SupabaseServiceClient,  # noqa: F811
    *,
    payment_method: str,
    fulfilment: str,
    delivery_fee: int = 0,
) -> str:
    # Pilot rule: one open cash order per customer. Close earlier test orders (test data).
    freed = conn.run(
        f"UPDATE public.orders SET cod = false WHERE customer_id = '{CUSTOMER_ID}' AND cod;"
    )
    assert freed.ok, freed.error
    product_id = _load_ids()["products"]["phone"]
    session_id = str(uuid.uuid4())
    subtotal = PRICE
    _insert_checkout_group(
        conn,
        session_id=session_id,
        idempotency_key=f"chk-{session_id}",
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        total=subtotal + delivery_fee,
    )
    listing_id = str(uuid.uuid4())
    _insert_tracked_listing(
        conn,
        listing_id=listing_id,
        vendor_id=VENDOR_A,
        product_id=product_id,
        stock_qty=10,
        price_ngwee=PRICE,
    )
    claim_reservation(listing_id=listing_id, checkout_group_id=session_id, qty=1, ttl_minutes=15)
    result = create_orders_atomic(
        client=pg_service.client,
        customer_id=CUSTOMER_ID,
        session_id=session_id,
        idempotency_key=f"call-{uuid.uuid4()}",
        payment_method=payment_method,  # type: ignore[arg-type]
        cart_lines=[
            CartLineInput(
                cart_item_id=str(uuid.uuid4()),
                listing_id=listing_id,
                vendor_id=VENDOR_A,
                qty=1,
                unit_price_ngwee=PRICE,
                title_snapshot="Chitenge wrap",
            )
        ],
        vendor_groups=[
            VendorFulfilmentInput(
                vendor_id=VENDOR_A,
                fulfilment=fulfilment,  # type: ignore[arg-type]
                delivery_zone="lusaka" if fulfilment == "delivery" else None,
                delivery_fee_ngwee=delivery_fee,
                subtotal_ngwee=subtotal,
            )
        ],
    )
    assert len(result.orders) == 1
    return result.orders[0].order_id


def _alerts(conn: PgConn, order_id: str) -> list[dict[str, Any]]:
    result = conn.run(
        f"SELECT row_to_json(n)::text FROM (SELECT channel, status, payload, dedupe_key "
        f"FROM public.notification_outbox WHERE template = '{COD_CALL_TEMPLATE}' "
        f"AND payload->>'order_id' = '{order_id}') n;"
    )
    assert result.ok, result.error
    return [json.loads(row) for row in result.rows]


def test_cash_delivery_order_alerts_each_admin_who_can_confirm_and_nobody_else(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    _seed_operators(db)
    order_id = _place(
        db, pg_service, payment_method="cod", fulfilment="delivery", delivery_fee=1500
    )

    rows = _alerts(db, order_id)

    recipients = {row["payload"]["recipient_id"] for row in rows}
    assert recipients == _admin_ids(db)
    assert {OPS, FINANCE_OP} <= recipients
    assert READER not in recipients
    for row in rows:
        assert row["channel"] == "email" and row["status"] == "pending"
        assert set(row["payload"]) == {
            "recipient_id",
            "order_id",
            "order_reference",
            "amount_ngwee",
        }
        assert row["payload"]["amount_ngwee"] == PRICE + 1500
        assert row["payload"]["order_reference"] == order_display_reference(order_id)


def test_the_alert_renders_with_the_order_and_amount_and_no_leftover_braces(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    order_id = _place(db, pg_service, payment_method="cod", fulfilment="delivery")
    row = _alerts(db, order_id)[0]

    parts = render_email_html(COD_CALL_TEMPLATE, locale="en", payload=row["payload"])

    text = " ".join(parts[:2])  # subject + html (the rest are i18n keys)
    assert order_display_reference(order_id) in text and "K200.00" in text
    assert "{" not in text
    # The payload (asserted above) holds no customer phone, so none can be rendered.
    assert "phone" not in row["payload"] and "contact_phone" not in row["payload"]


def test_no_alert_for_pickup_or_online_paid_orders(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    pickup = _place(db, pg_service, payment_method="cod", fulfilment="pickup")
    online = _place(db, pg_service, payment_method="mobile_money", fulfilment="delivery")

    assert _alerts(db, pickup) == []
    assert _alerts(db, online) == []


def test_running_the_alert_again_adds_nothing(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    order_id = _place(db, pg_service, payment_method="cod", fulfilment="delivery")
    before = len(_alerts(db, order_id))
    assert before > 0

    result = db.run(
        cod_confirm_call_alert_sql(
            order_id=order_id,
            order_reference=order_display_reference(order_id),
            total_ngwee=PRICE,
        )
    )

    assert result.ok, result.error
    assert len(_alerts(db, order_id)) == before
