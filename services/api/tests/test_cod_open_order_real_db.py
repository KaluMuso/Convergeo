"""Real-DB test for the one-open-COD-checkout pilot rule.

Kept out of tests/test_order_creation.py on purpose: that file is pinned by the
critical real-stack manifest (scripts/ci/critical-real-stack-nodes.txt).
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from app.errors import AppError
from app.services.orders.create import (
    CartLineInput,
    VendorFulfilmentInput,
    create_orders_atomic,
)
from app.services.stock.claim import claim_reservation
from app.supabase_client import SupabaseServiceClient
from tests.rls.conftest import PgConn
from tests.test_order_creation import (  # noqa: F401  (fixtures)
    CUSTOMER_ID,
    VENDOR_A,
    _group_status,
    _insert_checkout_group,
    _insert_tracked_listing,
    _load_ids,
    _order_count,
    db,
    db_url_env,
    pg_service,
    release_cod_slot,
)


def test_second_open_cod_checkout_is_refused_and_leaves_no_orders(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    release_cod_slot(db)
    # Cash needs a known phone (#1810): the guard refuses a buyer with none.
    assert db.run(
        f"UPDATE public.profiles SET phone = '+260971234567' WHERE id = '{CUSTOMER_ID}';"
    ).ok
    ids = _load_ids()
    price = 20_000  # under the K500 cash cap (#1810) so the one-open rule is what refuses
    listing_id = str(uuid.uuid4())
    _insert_tracked_listing(
        db,
        listing_id=listing_id,
        vendor_id=VENDOR_A,
        product_id=ids["products"]["phone"],
        stock_qty=5,
        price_ngwee=price,
    )

    def place(session_id: str) -> Any:
        _insert_checkout_group(
            db,
            session_id=session_id,
            idempotency_key=f"chk-{session_id}",
            subtotal=price,
            delivery_fee=0,
            total=price,
        )
        claim_reservation(
            listing_id=listing_id, checkout_group_id=session_id, qty=1, ttl_minutes=15
        )
        return create_orders_atomic(
            client=pg_service.client,
            customer_id=CUSTOMER_ID,
            session_id=session_id,
            idempotency_key=f"cod-{session_id}",
            payment_method="cod",
            cart_lines=[
                CartLineInput(
                    cart_item_id=str(uuid.uuid4()),
                    listing_id=listing_id,
                    vendor_id=VENDOR_A,
                    qty=1,
                    unit_price_ngwee=price,
                    title_snapshot=None,
                )
            ],
            vendor_groups=[
                VendorFulfilmentInput(
                    vendor_id=VENDOR_A,
                    fulfilment="pickup",
                    delivery_zone=None,
                    delivery_fee_ngwee=0,
                    subtotal_ngwee=price,
                )
            ],
        )

    first_session = str(uuid.uuid4())
    assert len(place(first_session).orders) == 1

    second_session = str(uuid.uuid4())
    with pytest.raises(AppError) as excinfo:
        place(second_session)
    assert excinfo.value.code == "checkout.cod_open_order_limit"
    assert excinfo.value.http_status == 422
    assert _order_count(db, second_session) == 0
    assert _group_status(db, second_session) == "pending"
    release_cod_slot(db)
