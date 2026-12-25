"""Real-DB tests for #1810: cumulative open cash cap and the two-strike cash ban.

Kept out of tests/test_order_creation.py on purpose (pinned by the critical real-stack
manifest). Needs migration 20261224110000.
"""

# ruff: noqa: F811
from __future__ import annotations

import threading
import uuid
from typing import Any

import pytest
from app.errors import AppError
from app.services.orders.cod_strikes import record_cod_strike, reset_cod_strike
from app.services.orders.create import (
    CartLineInput,
    VendorFulfilmentInput,
    create_orders_atomic,
)
from app.services.stock.claim import claim_reservation
from app.supabase_client import SupabaseServiceClient
from tests.rls.conftest import PgConn
from tests.test_order_creation import (  # noqa: F401  (fixtures)
    VENDOR_A,
    _load_ids,
    db,
    db_url_env,
    pg_service,
)

ACCOUNT_A = "11111111-1111-1111-1111-111111111111"
ACCOUNT_B = "22222222-2222-2222-2222-222222222222"
ADMIN = "99999999-9999-9999-9999-999999999999"
SHARED_PHONE = "+260971234567"
LISTING_ID = "cccccccc-0000-0000-0000-000000001810"


@pytest.fixture(autouse=True)
def _clean(db: PgConn) -> None:  # noqa: F811
    """Start every test with no open cash orders, no strikes and the default cap."""
    for sql in (
        "UPDATE public.orders SET cod = false WHERE cod;",
        "DELETE FROM public.cod_strikes;",
        "DELETE FROM public.platform_config WHERE key = 'cod_open_cap_ngwee';",
        f"UPDATE public.profiles SET phone = '+260971000001' WHERE id = '{ACCOUNT_A}';",
        f"UPDATE public.profiles SET phone = '+260971000002' WHERE id = '{ACCOUNT_B}';",
    ):
        assert db.run(sql).ok


def _set_phone(db: PgConn, account: str, phone: str) -> None:
    assert db.run(f"UPDATE public.profiles SET phone = '{phone}' WHERE id = '{account}';").ok


def _place(
    db: PgConn,
    service: SupabaseServiceClient,
    *,
    account: str,
    total: int,
    contact_phone: str | None = None,
    method: str = "cod",
) -> Any:
    session_id = str(uuid.uuid4())
    listing_id = LISTING_ID  # one reused listing: vendors have a listing cap
    ids = _load_ids()
    phone_sql = f"'{contact_phone}'" if contact_phone else "NULL"
    for sql in (
        f"""INSERT INTO public.vendor_listings (id, vendor_id, product_id, price_ngwee,
              condition, stock_mode, stock_qty, status)
            VALUES ('{listing_id}', '{VENDOR_A}', '{ids["products"]["phone"]}', {total},
              'new', 'tracked', 5, 'active')
            ON CONFLICT (id) DO UPDATE
              SET price_ngwee = EXCLUDED.price_ngwee, stock_qty = 5, status = 'active';""",
        f"""INSERT INTO public.checkout_groups (id, customer_id, idempotency_key,
              subtotal_ngwee, delivery_fee_ngwee, total_ngwee, status, contact_phone)
            VALUES ('{session_id}', '{account}', 'chk-{session_id}', {total}, 0, {total},
              'pending', {phone_sql});""",
    ):
        assert db.run(sql).ok
    claim_reservation(listing_id=listing_id, checkout_group_id=session_id, qty=1, ttl_minutes=15)
    return create_orders_atomic(
        client=service.client,
        customer_id=account,
        session_id=session_id,
        idempotency_key=f"idem-{session_id}",
        payment_method=method,
        cart_lines=[
            CartLineInput(
                cart_item_id=str(uuid.uuid4()),
                listing_id=listing_id,
                vendor_id=VENDOR_A,
                qty=1,
                unit_price_ngwee=total,
                title_snapshot=None,
            )
        ],
        vendor_groups=[
            VendorFulfilmentInput(
                vendor_id=VENDOR_A,
                fulfilment="pickup",
                delivery_zone=None,
                delivery_fee_ngwee=0,
                subtotal_ngwee=total,
            )
        ],
    )


def _refuse(db: PgConn, order_id: str, kind: str = "refusal") -> str:
    return record_cod_strike(
        order_id=order_id, kind=kind, note="buyer refused at door", actor_id=ADMIN
    )  # type: ignore[arg-type]


def test_two_parallel_k300_checkouts_same_phone_only_one_passes(
    db: PgConn,
    db_url_env: None,
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    _set_phone(db, ACCOUNT_A, SHARED_PHONE)
    _set_phone(db, ACCOUNT_B, "0971234567")  # same number, written another way
    results: list[object] = []
    barrier = threading.Barrier(2)

    def run(account: str) -> None:
        barrier.wait()
        try:
            results.append(_place(db, pg_service, account=account, total=30_000))
        except AppError as exc:
            results.append(exc)

    threads = [threading.Thread(target=run, args=(a,)) for a in (ACCOUNT_A, ACCOUNT_B)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    refused = [r for r in results if isinstance(r, AppError)]
    assert len(results) == 2
    assert len(refused) == 1, results
    assert refused[0].code in {"checkout.cod_open_cap", "checkout.cod_open_order_limit"}


def test_second_account_with_same_phone_is_capped_but_other_phone_is_not(
    db: PgConn,
    db_url_env: None,
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    _set_phone(db, ACCOUNT_A, SHARED_PHONE)
    _set_phone(db, ACCOUNT_B, "+260971234567")
    assert len(_place(db, pg_service, account=ACCOUNT_A, total=30_000).orders) == 1
    with pytest.raises(AppError) as excinfo:
        _place(db, pg_service, account=ACCOUNT_B, total=30_000)
    assert excinfo.value.code == "checkout.cod_open_cap"
    assert excinfo.value.details["message_key"] == "checkout.payment.codOpenCap"
    # A different phone is a different buyer: allowed.
    _set_phone(db, ACCOUNT_B, "+260971999999")
    assert len(_place(db, pg_service, account=ACCOUNT_B, total=30_000).orders) == 1


def test_contact_phone_on_the_checkout_counts_as_the_same_phone(
    db: PgConn,
    db_url_env: None,
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    _set_phone(db, ACCOUNT_A, "+260971000001")
    _set_phone(db, ACCOUNT_B, "+260971000002")
    assert _place(db, pg_service, account=ACCOUNT_A, total=30_000, contact_phone=SHARED_PHONE)
    with pytest.raises(AppError) as excinfo:
        _place(db, pg_service, account=ACCOUNT_B, total=30_000, contact_phone=SHARED_PHONE)
    assert excinfo.value.code == "checkout.cod_open_cap"


def test_cap_includes_exactly_k500_and_frees_on_delivery_or_cancel(
    db: PgConn,
    db_url_env: None,
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    _set_phone(db, ACCOUNT_A, SHARED_PHONE)
    _set_phone(db, ACCOUNT_B, SHARED_PHONE)
    first = _place(db, pg_service, account=ACCOUNT_A, total=30_000)
    # 30000 + 20000 = 50000 = exactly K500: allowed.
    second = _place(db, pg_service, account=ACCOUNT_B, total=20_000)
    assert len(second.orders) == 1
    # Cancel before dispatch frees the allowance: A's K300 goes, B's K200 stays open.
    assert db.run(
        f"UPDATE public.orders SET status = 'cancelled' WHERE id = '{first.orders[0].order_id}';"
    ).ok
    # Open is now K200 (B). A new K300 from A is exactly K500: allowed.
    third = _place(db, pg_service, account=ACCOUNT_A, total=30_000)
    assert len(third.orders) == 1
    # Open is now K500 exactly. One ngwee more from anyone on the phone is refused by the cap.
    assert db.run(
        f"UPDATE public.orders SET status = 'cancelled' WHERE id = '{third.orders[0].order_id}';"
    ).ok
    assert db.run(
        "INSERT INTO public.platform_config (key, value, description) "
        "VALUES ('cod_open_cap_ngwee', '20000'::jsonb, 'test') "
        "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;"
    ).ok
    with pytest.raises(AppError) as excinfo:
        _place(db, pg_service, account=ACCOUNT_A, total=1)  # 20000 open + 1 > 20000
    assert excinfo.value.code == "checkout.cod_open_cap"


def test_delivered_order_frees_the_allowance(
    db: PgConn,
    db_url_env: None,
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    _set_phone(db, ACCOUNT_A, SHARED_PHONE)
    _set_phone(db, ACCOUNT_B, SHARED_PHONE)
    first = _place(db, pg_service, account=ACCOUNT_A, total=40_000)
    with pytest.raises(AppError):
        _place(db, pg_service, account=ACCOUNT_B, total=20_000)
    assert db.run(
        f"UPDATE public.orders SET status = 'delivered' WHERE id = '{first.orders[0].order_id}';"
    ).ok
    assert len(_place(db, pg_service, account=ACCOUNT_B, total=20_000).orders) == 1


def test_two_refusals_block_cash_for_account_and_phone_but_not_prepaid(
    db: PgConn,
    db_url_env: None,
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    _set_phone(db, ACCOUNT_A, SHARED_PHONE)
    _set_phone(db, ACCOUNT_B, SHARED_PHONE)
    one = _place(db, pg_service, account=ACCOUNT_A, total=10_000)
    _refuse(db, str(one.orders[0].order_id))
    db.run("UPDATE public.orders SET cod = false WHERE cod;")  # free the one-open rule
    two = _place(db, pg_service, account=ACCOUNT_A, total=10_000)  # one strike: still allowed
    _refuse(db, str(two.orders[0].order_id), "no_show")
    db.run("UPDATE public.orders SET cod = false WHERE cod;")
    for account in (ACCOUNT_A, ACCOUNT_B):  # banned account AND the same phone
        with pytest.raises(AppError) as excinfo:
            _place(db, pg_service, account=account, total=10_000)
        assert excinfo.value.code == "checkout.cod_disabled_strikes"
    # Prepaid still works for the banned account.
    assert len(_place(db, pg_service, account=ACCOUNT_A, total=10_000, method="momo").orders) == 1


def test_courier_fault_is_not_a_strike(
    db: PgConn, db_url_env: None, pg_service: SupabaseServiceClient
) -> None:  # noqa: F811
    _set_phone(db, ACCOUNT_A, SHARED_PHONE)
    order = _place(db, pg_service, account=ACCOUNT_A, total=10_000)
    with pytest.raises(AppError) as excinfo:
        record_cod_strike(
            order_id=str(order.orders[0].order_id),
            kind="courier_fault",  # type: ignore[arg-type]
            note="rider never came",
            actor_id=ADMIN,
        )
    assert excinfo.value.code == "cod_strike_kind_invalid"
    assert db.run("SELECT count(*) FROM public.cod_strikes;").rows == ["0"]


def test_strike_is_idempotent_per_order_and_audited(
    db: PgConn,
    db_url_env: None,
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    order = _place(db, pg_service, account=ACCOUNT_A, total=10_000)
    first = _refuse(db, str(order.orders[0].order_id))
    again = _refuse(db, str(order.orders[0].order_id))
    assert first == again
    assert db.run("SELECT count(*) FROM public.cod_strikes;").rows == ["1"]
    audit = db.run(
        f"SELECT count(*) FROM public.audit_log WHERE entity_id = '{first}' "
        "AND action = 'admin.cod.strike_recorded';"
    )
    assert audit.rows == ["1"]


def test_reset_needs_a_reason_works_once_and_is_audited(
    db: PgConn,
    db_url_env: None,
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    order = _place(db, pg_service, account=ACCOUNT_A, total=10_000)
    strike = _refuse(db, str(order.orders[0].order_id))
    for bad in ("", "   "):
        with pytest.raises(AppError) as excinfo:
            reset_cod_strike(strike_id=strike, reason=bad, actor_id=ADMIN)
        assert excinfo.value.code == "cod_strike_reason_required"
    assert db.run(f"SELECT reset_at IS NULL FROM public.cod_strikes WHERE id='{strike}';").rows == [
        "t"
    ]
    reset_cod_strike(
        strike_id=strike, reason="buyer proved the rider never arrived", actor_id=ADMIN
    )
    with pytest.raises(AppError) as excinfo:
        reset_cod_strike(strike_id=strike, reason="again", actor_id=ADMIN)
    assert excinfo.value.code == "cod_strike_already_reset"
    audit = db.run(
        f"SELECT reason FROM public.audit_log WHERE entity_id = '{strike}' "
        "AND action = 'admin.cod.strike_reset';"
    )
    assert audit.rows == ["buyer proved the rider never arrived"]
    with pytest.raises(AppError) as missing:
        reset_cod_strike(strike_id=str(uuid.uuid4()), reason="x", actor_id=ADMIN)
    assert missing.value.code == "not_found"


def test_reset_lifts_the_ban(
    db: PgConn,
    db_url_env: None,
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    strikes = []
    for _ in range(2):
        order = _place(db, pg_service, account=ACCOUNT_A, total=10_000)
        strikes.append(_refuse(db, str(order.orders[0].order_id)))
        db.run("UPDATE public.orders SET cod = false WHERE cod;")
    with pytest.raises(AppError):
        _place(db, pg_service, account=ACCOUNT_A, total=10_000)
    reset_cod_strike(strike_id=strikes[0], reason="mistaken no-show", actor_id=ADMIN)
    assert len(_place(db, pg_service, account=ACCOUNT_A, total=10_000).orders) == 1


def test_lookup_error_fails_closed_for_cash_but_not_prepaid(
    db: PgConn,
    db_url_env: None,
    pg_service: SupabaseServiceClient,  # noqa: F811
) -> None:
    assert db.run("ALTER TABLE public.cod_strikes RENAME TO cod_strikes_gone;").ok
    try:
        with pytest.raises(Exception):  # noqa: B017  (any failure must refuse the cash order)
            _place(db, pg_service, account=ACCOUNT_A, total=10_000)
        assert (
            len(_place(db, pg_service, account=ACCOUNT_A, total=10_000, method="momo").orders) == 1
        )
    finally:
        assert db.run("ALTER TABLE public.cod_strikes_gone RENAME TO cod_strikes;").ok


def test_phone_key_normalises_every_spelling(db: PgConn) -> None:  # noqa: F811
    for raw in ("0971234567", "260971234567", "+260 97 123 4567", "971234567", "+260-971-234-567"):
        assert db.run(f"SELECT public.cod_phone_key('{raw}');").rows == ["+260971234567"], raw
    assert db.run("SELECT public.cod_phone_key('12345') IS NULL;").rows == ["t"]


def test_changing_profile_phone_after_ordering_does_not_free_the_cap(
    db: PgConn, db_url_env: None, pg_service: SupabaseServiceClient
) -> None:
    _set_phone(db, ACCOUNT_A, SHARED_PHONE)
    _set_phone(db, ACCOUNT_B, SHARED_PHONE)
    assert _place(db, pg_service, account=ACCOUNT_A, total=50_000)
    _set_phone(db, ACCOUNT_A, "+260971555555")  # A moves to a new number
    with pytest.raises(AppError) as excinfo:
        _place(db, pg_service, account=ACCOUNT_B, total=10_000)
    assert excinfo.value.code == "checkout.cod_open_cap"


def test_strike_lands_on_the_phone_saved_at_placement(
    db: PgConn, db_url_env: None, pg_service: SupabaseServiceClient
) -> None:
    _set_phone(db, ACCOUNT_A, SHARED_PHONE)
    order = _place(db, pg_service, account=ACCOUNT_A, total=10_000)
    _set_phone(db, ACCOUNT_A, "+260971555555")
    strike = _refuse(db, str(order.orders[0].order_id))
    stored = db.run(
        f"SELECT phone_hashes = ARRAY[public.cod_phone_hash('+260971234567')] "
        f"FROM public.cod_strikes WHERE id = '{strike}';"
    ).rows
    assert stored == ["t"]
    assert (
        "+260"
        not in db.run(
            f"SELECT phone_hashes::text FROM public.cod_strikes WHERE id = '{strike}';"
        ).rows[0]
    )


def test_cash_without_any_phone_is_refused_but_prepaid_is_not(
    db: PgConn, db_url_env: None, pg_service: SupabaseServiceClient
) -> None:
    assert db.run(f"UPDATE public.profiles SET phone = NULL WHERE id = '{ACCOUNT_A}';").ok
    with pytest.raises(AppError) as excinfo:
        _place(db, pg_service, account=ACCOUNT_A, total=10_000)
    assert excinfo.value.code == "checkout.cod_phone_required"
    assert len(_place(db, pg_service, account=ACCOUNT_A, total=10_000, method="momo").orders) == 1


def test_erased_phone_still_counts_for_the_cap_and_no_raw_phone_is_kept(
    db: PgConn, db_url_env: None, pg_service: SupabaseServiceClient
) -> None:
    _set_phone(db, ACCOUNT_A, SHARED_PHONE)
    _set_phone(db, ACCOUNT_B, SHARED_PHONE)
    order = _place(db, pg_service, account=ACCOUNT_A, total=50_000, contact_phone=SHARED_PHONE)
    group = db.run(
        f"SELECT checkout_group_id FROM public.orders WHERE id = '{order.orders[0].order_id}';"
    ).rows[0]
    # Account erasure: profile phone and typed contact phone are removed.
    assert db.run(f"UPDATE public.profiles SET phone = NULL WHERE id = '{ACCOUNT_A}';").ok
    assert db.run(
        f"UPDATE public.checkout_groups SET contact_phone = NULL WHERE id = '{group}';"
    ).ok
    stored = db.run(
        f"SELECT cod_phone_hashes::text FROM public.checkout_groups WHERE id = '{group}';"
    )
    assert "+260" not in stored.rows[0]
    with pytest.raises(AppError) as excinfo:
        _place(db, pg_service, account=ACCOUNT_B, total=10_000)
    assert excinfo.value.code == "checkout.cod_open_cap"


def test_refusal_closes_the_order_then_a_later_strike_still_blocks_the_phone(
    db: PgConn, db_url_env: None, pg_service: SupabaseServiceClient
) -> None:
    _set_phone(db, ACCOUNT_A, SHARED_PHONE)
    _set_phone(db, ACCOUNT_B, SHARED_PHONE)
    for _ in range(2):
        order = _place(db, pg_service, account=ACCOUNT_A, total=10_000)
        order_id = str(order.orders[0].order_id)
        assert db.run(f"UPDATE public.orders SET status = 'cancelled' WHERE id = '{order_id}';").ok
        assert db.run(f"UPDATE public.profiles SET phone = NULL WHERE id = '{ACCOUNT_A}';").ok
        _refuse(db, order_id)  # admin confirms the refusal after the order closed
        _set_phone(db, ACCOUNT_A, SHARED_PHONE)
    for account in (ACCOUNT_A, ACCOUNT_B):
        with pytest.raises(AppError) as excinfo:
            _place(db, pg_service, account=account, total=10_000)
        assert excinfo.value.code == "checkout.cod_disabled_strikes"


def test_the_phone_code_salt_is_not_readable_by_customers(db: PgConn) -> None:
    result = db.as_rls_tester().run_as(
        "authenticated", "SELECT count(*) FROM public.cod_private_config;", user_id=ACCOUNT_A
    )
    assert not result.ok or result.rows == ["0"]


def test_missing_salt_raises_instead_of_unsalted_codes(db: PgConn) -> None:
    assert db.run("DELETE FROM public.cod_private_config WHERE key = 'phone_hash_salt';").ok
    try:
        result = db.run("SELECT public.cod_phone_hash('+260971234567');")
        assert not result.ok and "FIXA_COD_SALT_MISSING" in (result.error or "")
    finally:
        assert db.run(
            "INSERT INTO public.cod_private_config (key, value) "
            "VALUES ('phone_hash_salt', gen_random_uuid()::text) ON CONFLICT (key) DO NOTHING;"
        ).ok
