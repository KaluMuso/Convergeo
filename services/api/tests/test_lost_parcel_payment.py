"""Paying a shop for a parcel lost or damaged with the rider, on a real database.

Skipped when no Postgres is reachable; the route tests at the end need none.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Generator
from typing import Any, cast
from unittest.mock import MagicMock, patch

import pytest
from app.errors import AppError
from app.services.dispatch import lost_parcel as lp
from app.services.ledger.engine import LedgerError, post_transaction
from app.services.payouts.eligibility import released_balance_ngwee
from fastapi import Request
from fastapi.testclient import TestClient
from tests.rls.conftest import (
    PgConn,
    apply_migrations,
    reset_public_schema_for_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)
from tests.test_release import CUSTOMER_ID, VENDOR_A, _insert_order, seed_ledger_accounts

ADMIN_ID = "99999999-9999-9999-9999-999999999998"
VENDOR_A_OWNER = "33333333-3333-3333-3333-333333333333"
NOTE = "The rider says the bag was stolen in Kalingalinga"


def _ok(db: PgConn, sql: str) -> list[str]:
    result = db.run(sql)
    assert result.ok, result.error
    return result.rows


@pytest.fixture(scope="module")
def db() -> Generator[PgConn, None, None]:
    url = resolve_db_url()
    conn = PgConn(url)
    if not conn.run("SELECT 1").ok:
        pytest.skip(f"Postgres not reachable at {url}")
    if not schema_ready(conn):
        reset_public_schema_for_migrations(conn)
        apply_migrations(conn)
    seed_matrix_fixtures(conn)
    seed_ledger_accounts(conn)
    _ok(
        conn,
        f"INSERT INTO auth.users (id, email) VALUES ('{ADMIN_ID}', 'lp-admin@test.test') "
        "ON CONFLICT (id) DO NOTHING;"
        "INSERT INTO public.privacy_consents (user_id, purpose, version, granted, source) "
        f"VALUES ('{CUSTOMER_ID}', 'delivery_partner_share', '2026-11-13', true, 'checkout');",
    )
    yield conn


@pytest.fixture(autouse=True)
def _switched_on(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if "db" not in request.fixturenames:
        return
    db: PgConn = request.getfixturevalue("db")
    monkeypatch.setenv("SUPABASE_DB_URL", db.dsn)
    _ok(
        db,
        "UPDATE public.feature_flags SET enabled = true WHERE flag = 'lost_parcel_payments';"
        "UPDATE public.platform_config SET value = '100000'::jsonb "
        "WHERE key = 'lost_parcel_cap_ngwee';",
    )


def _dispatch(
    db: PgConn,
    order_id: str,
    *,
    status: str = "failed",
    signed: bool = True,
    direction: str = "delivery",
) -> str:
    dispatch_id, courier_id = str(uuid.uuid4()), str(uuid.uuid4())
    via = "'vendor_ack'" if direction == "return" else "'handover_code'"
    _ok(
        db,
        f"INSERT INTO public.courier_partners (id, name, contact_whatsapp_e164) "
        f"VALUES ('{courier_id}', 'Rider {courier_id[:8]}', '+260977000001');"
        "INSERT INTO public.dispatch_requests "
        "(id, order_id, courier_partner_id, status, direction, picked_up_at, delivered_via) "
        f"VALUES ('{dispatch_id}', '{order_id}', '{courier_id}', '{status}', '{direction}', "
        f"{'now()' if signed else 'NULL'}, {via if status == 'delivered' else 'NULL'});",
    )
    return dispatch_id


def _order(
    db: PgConn,
    *,
    price: int = 45_000,
    status: str = "cancelled",
    cod: bool = False,
    signed: bool = True,
    dispatched: bool = True,
    kind: str = "product",
) -> str:
    order_id = str(uuid.uuid4())
    _insert_order(db, order_id=order_id, group_id=str(uuid.uuid4()), status=status)
    _ok(
        db,
        f"UPDATE public.orders SET cod = {str(cod).lower()} WHERE id = '{order_id}';"
        f"UPDATE public.order_items SET unit_price_ngwee = {price}, item_kind = '{kind}' "
        f"WHERE order_id = '{order_id}';",
    )
    if dispatched:
        _dispatch(db, order_id, signed=signed)
    return order_id


def _pay(order_id: str, amount: int = 45_000, **overrides: Any) -> lp.LostParcelPayment:
    values: dict[str, Any] = {
        "reason": "lost",
        "amount_ngwee": amount,
        "note": NOTE,
        "admin_user_id": ADMIN_ID,
        "request_id": "req-1",
        **overrides,
    }
    return lp.pay_lost_parcel(order_id=order_id, **values)


def _postings(db: PgConn, order_id: str) -> dict[str, int]:
    rows = _ok(
        db,
        "SELECT a.kind, sum(p.amount_ngwee) FROM public.ledger_transactions t "
        "JOIN public.ledger_postings p ON p.transaction_id = t.id "
        "JOIN public.ledger_accounts a ON a.id = p.account_id "
        f"WHERE t.order_id = '{order_id}' GROUP BY a.kind;",
    )
    return {kind: int(amount) for kind, amount in (row.split("|") for row in rows)}


def _count(db: PgConn, table: str, column: str, order_id: str) -> int:
    return int(_ok(db, f"SELECT count(*) FROM public.{table} WHERE {column}='{order_id}';")[0])


def _assert_nothing_paid(db: PgConn, order_id: str) -> None:
    assert _count(db, "lost_parcel_payments", "order_id", order_id) == 0
    assert _ok(
        db,
        "SELECT count(*) FROM public.ledger_transactions "
        f"WHERE order_id='{order_id}' AND kind='lost_parcel_payment';",
    ) == ["0"]


def test_it_ships_switched_off_with_a_k1000_limit() -> None:
    from pathlib import Path

    sql = next(
        (Path(__file__).resolve().parents[3] / "supabase/migrations").glob(
            "*_lost_parcel_payments.sql"
        )
    ).read_text()
    assert "('lost_parcel_payments', false," in sql
    assert "('lost_parcel_cap_ngwee', '100000'::jsonb," in sql


@pytest.mark.parametrize("cod", [False, True])
def test_the_shop_gets_the_full_item_price(db: PgConn, cod: bool) -> None:
    order_id = _order(db, cod=cod)
    before = released_balance_ngwee(VENDOR_A)
    paid = _pay(order_id)
    assert (paid.paid_ngwee, paid.item_ngwee, paid.replayed) == (45_000, 45_000, False)
    assert _postings(db, order_id) == {"parcel_loss_expense": 45_000, "vendor_payable": -45_000}
    assert released_balance_ngwee(VENDOR_A) == before + 45_000
    audit = _ok(
        db,
        "SELECT actor, reason, request_id, after->>'paid_ngwee' FROM public.audit_log "
        f"WHERE entity_id='{order_id}' AND action='order.lost_parcel_paid';",
    )
    assert audit == [f"{ADMIN_ID}|{NOTE}|req-1|45000"]


def test_the_limit_is_per_order(db: PgConn) -> None:
    order_id = _order(db, price=250_000)
    check = lp.check_lost_parcel(order_id)
    assert (check.problem, check.item_ngwee, check.pay_ngwee) == (None, 250_000, 100_000)
    paid = _pay(order_id, 100_000, reason="damaged")
    assert (paid.paid_ngwee, paid.item_ngwee) == (100_000, 250_000)


def test_a_coupon_the_shop_funds_comes_off(db: PgConn) -> None:
    order_id = _order(db)
    _ok(
        db,
        # The redemption row itself doesn't matter here, so its foreign key is skipped.
        "BEGIN; SET LOCAL session_replication_role = replica;"
        "UPDATE public.orders SET coupon_funder='vendor', coupon_discount_ngwee=5000, "
        f"coupon_redemption_id='{uuid.uuid4()}' WHERE id='{order_id}'; COMMIT;",
    )
    assert lp.check_lost_parcel(order_id).pay_ngwee == 40_000


def test_the_same_request_twice_pays_once(db: PgConn) -> None:
    order_id = _order(db)
    first, second = _pay(order_id), _pay(order_id)
    assert second.replayed and second.recorded_at == first.recorded_at
    assert _postings(db, order_id)["vendor_payable"] == -45_000
    for change in (
        {"reason": "damaged"},
        {"note": "A different story from the rider"},
        {"admin_user_id": VENDOR_A_OWNER},
        {"amount_ngwee": 44_000},
    ):
        with pytest.raises(AppError) as err:
            _pay(order_id, **change)
        assert err.value.code == "lost_parcel_already_paid"
    assert _count(db, "lost_parcel_payments", "order_id", order_id) == 1


def test_two_admins_at_once_pay_once(db: PgConn) -> None:
    order_id = _order(db)
    barrier = threading.Barrier(2)
    real = post_transaction
    results: list[str] = []

    def together(**kwargs: Any) -> Any:
        barrier.wait(timeout=20)
        return real(**kwargs)

    def run(note: str) -> None:
        try:
            _pay(order_id, note=note)
            results.append("paid")
        except AppError as exc:
            results.append(exc.code)

    with patch.object(lp, "post_transaction", side_effect=together):
        threads = [
            threading.Thread(target=run, args=(f"Admin number {n} saw this",)) for n in (1, 2)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
    assert sorted(results) == ["lost_parcel_already_paid", "paid"]
    assert _postings(db, order_id) == {"parcel_loss_expense": 45_000, "vendor_payable": -45_000}


def _refused(db: PgConn, order_id: str, problem: str, amount: int = 45_000) -> None:
    assert lp.check_lost_parcel(order_id).problem == problem
    with pytest.raises(AppError) as err:
        _pay(order_id, amount)
    assert err.value.code == f"lost_parcel_{problem}"
    _assert_nothing_paid(db, order_id)


def test_refused_while_switched_off(db: PgConn) -> None:
    order_id = _order(db)
    _ok(
        db,
        "UPDATE public.feature_flags SET enabled=false WHERE flag='lost_parcel_payments';",
    )
    _refused(db, order_id, "switched_off")


@pytest.mark.parametrize("status", ["ready", "shipped", "delivered", "completed"])
def test_refused_until_the_order_is_cancelled(db: PgConn, status: str) -> None:
    _refused(db, _order(db, status=status), "order_not_cancelled")


def test_refused_when_the_rider_never_signed(db: PgConn) -> None:
    _refused(db, _order(db, signed=False), "rider_never_signed")
    _refused(db, _order(db, dispatched=False), "rider_never_signed")


def test_refused_when_a_later_attempt_never_left_the_shop(db: PgConn) -> None:
    order_id = _order(db)
    _dispatch(db, order_id, signed=False)
    _refused(db, order_id, "rider_never_signed")


def test_the_reason_the_delivery_failed_is_shown(db: PgConn) -> None:
    order_id = _order(db)
    _ok(
        db,
        "UPDATE public.dispatch_requests SET failure_code='customer_refused', "
        f"failure_reason='Did not want it' WHERE order_id='{order_id}';",
    )
    check = lp.check_lost_parcel(order_id)
    assert (check.failure_code, check.failure_reason) == ("customer_refused", "Did not want it")


def test_refused_when_the_normal_payment_has_started(db: PgConn) -> None:
    order_id = _order(db)
    _ok(
        db,
        f"INSERT INTO public.order_money_gates (order_id, gate) VALUES ('{order_id}', 'release');",
    )
    _refused(db, order_id, "shop_already_paid")


def test_the_buyers_refund_does_not_block_the_shops_payment(db: PgConn) -> None:
    order_id = _order(db)
    _ok(
        db,
        f"INSERT INTO public.order_money_gates (order_id, gate) VALUES ('{order_id}', 'refund');",
    )
    assert _pay(order_id).paid_ngwee == 45_000


def test_refused_when_the_parcel_came_back_to_the_shop(db: PgConn) -> None:
    order_id = _order(db)
    _dispatch(db, order_id, status="delivered", direction="return")
    _refused(db, order_id, "parcel_not_lost")


def test_refused_while_a_return_is_on_the_road(db: PgConn) -> None:
    order_id = _order(db)
    _dispatch(db, order_id, status="picked_up", direction="return")
    _refused(db, order_id, "parcel_not_lost")


def test_a_parcel_lost_on_the_way_back_is_paid(db: PgConn) -> None:
    order_id = _order(db)
    _dispatch(db, order_id, status="failed", direction="return")
    assert _pay(order_id).paid_ngwee == 45_000


@pytest.mark.parametrize("kind", ["release_to_vendor", "cod_collected", "cod_collected_by_vendor"])
def test_refused_when_the_shop_already_has_the_money(db: PgConn, kind: str) -> None:
    order_id = _order(db)
    _ok(
        db,
        "INSERT INTO public.ledger_transactions (kind, order_id, idempotency_key) "
        f"VALUES ('{kind}', '{order_id}', '{kind}-{order_id}');",
    )
    _refused(db, order_id, "shop_already_paid")


def test_refused_for_anything_but_goods(db: PgConn) -> None:
    _refused(db, _order(db, kind="service_deposit"), "not_goods")


@pytest.mark.parametrize("value", ["0", "-5", '"100000"', "1000.5", "null"])
def test_a_missing_or_broken_limit_pays_nothing(db: PgConn, value: str) -> None:
    order_id = _order(db)
    _ok(
        db,
        f"UPDATE public.platform_config SET value='{value}'::jsonb "
        "WHERE key='lost_parcel_cap_ngwee';",
    )
    _refused(db, order_id, "limit_not_set")


def test_an_amount_the_admin_did_not_see_is_refused(db: PgConn) -> None:
    order_id = _order(db)
    with pytest.raises(AppError) as err:
        _pay(order_id, 45_001)
    assert err.value.code == "lost_parcel_amount_changed"
    _assert_nothing_paid(db, order_id)


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (
            "UPDATE public.platform_config SET value='30000'::jsonb "
            "WHERE key='lost_parcel_cap_ngwee';",
            "lost_parcel_amount_changed",
        ),
        (
            "UPDATE public.feature_flags SET enabled=false WHERE flag='lost_parcel_payments';",
            "lost_parcel_switched_off",
        ),
    ],
)
def test_the_rule_runs_again_inside_the_money_transaction(
    db: PgConn, change: str, code: str
) -> None:
    order_id = _order(db)
    real = post_transaction

    def changed_first(**kwargs: Any) -> Any:
        _ok(db, change)
        return real(**kwargs)

    with (
        patch.object(lp, "post_transaction", side_effect=changed_first),
        pytest.raises(AppError) as err,
    ):
        _pay(order_id)
    assert err.value.code == code
    _assert_nothing_paid(db, order_id)


def test_a_failed_record_rolls_the_money_back(db: PgConn) -> None:
    order_id = _order(db)
    with (
        patch.object(lp, "_record_sql", return_value="SELECT 1/0;"),
        pytest.raises(AppError) as err,
    ):
        _pay(order_id)
    assert err.value.code == "lost_parcel_unavailable"
    _assert_nothing_paid(db, order_id)


def test_an_admin_cannot_pay_their_own_shop(db: PgConn) -> None:
    order_id = _order(db)
    with pytest.raises(AppError) as err:
        _pay(order_id, admin_user_id=VENDOR_A_OWNER)
    assert err.value.code == "lost_parcel_own_shop"
    _assert_nothing_paid(db, order_id)
    assert _pay(order_id, admin_user_id=VENDOR_A_OWNER, superadmin=True).paid_ngwee == 45_000


def test_text_in_the_note_stays_text(db: PgConn) -> None:
    order_id = _order(db)
    note = "It's gone'; DROP TABLE public.lost_parcel_payments; -- $$ \\ %s"
    _pay(order_id, note=note)
    assert _ok(
        db, f"SELECT note FROM public.lost_parcel_payments WHERE order_id='{order_id}';"
    ) == [note]


def test_shops_and_buyers_cannot_read_or_call_it(db: PgConn) -> None:
    order_id = _order(db)
    _pay(order_id)
    for role, user in (
        ("anon", ""),
        ("authenticated", VENDOR_A_OWNER),
        ("authenticated", CUSTOMER_ID),
    ):
        for sql in (
            "SELECT * FROM public.lost_parcel_payments",
            f"SELECT public.lost_parcel_payment_check('{order_id}')",
        ):
            result = db.run(
                f"BEGIN; SET LOCAL ROLE {role}; "
                f"SET LOCAL request.jwt.claim.sub = '{user}'; {sql}; COMMIT;"
            )
            assert not result.ok and "permission denied" in (result.error or "")


def test_a_database_failure_is_not_an_answer() -> None:
    broken = type("R", (), {"ok": False, "rows": [], "error": "down"})()
    with patch.object(lp, "run_sql_script", return_value=broken), pytest.raises(AppError) as err:
        lp.check_lost_parcel(str(uuid.uuid4()))
    assert err.value.http_status == 503


def test_an_unknown_ledger_error_says_nothing_about_the_database() -> None:
    check = lp.LostParcelCheck(str(uuid.uuid4()), None, VENDOR_A, None, 100, 100, 100)
    with (
        patch.object(lp, "check_lost_parcel", return_value=check),
        patch.object(lp, "_refuse_own_shop"),
        patch.object(lp, "ensure_vendor_ledger_accounts"),
        patch.object(lp, "post_transaction", side_effect=LedgerError("secret detail")),
        pytest.raises(AppError) as err,
    ):
        _pay(check.order_id, 100)
    assert err.value.code == "lost_parcel_unavailable"
    assert "secret" not in err.value.message


@pytest.mark.parametrize("note", ["short", "         x         ", "x" * 501])
def test_a_note_is_required(note: str) -> None:
    with pytest.raises(AppError) as err:
        _pay(str(uuid.uuid4()), note=note)
    assert err.value.http_status == 422


ROUTE = "/admin/orders/11111111-2222-3333-4444-555555555555/lost-parcel-payment"
BODY = {
    "reason": "lost",
    "amount_ngwee": 45_000,
    "note": NOTE,
    "shop_did_not_get_goods_back": True,
}


def _client(monkeypatch: pytest.MonkeyPatch, *roles: str) -> TestClient:
    from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
    from app.core.auth import CurrentUser, get_current_user
    from app.main import create_app

    monkeypatch.setattr(
        "app.core.ratelimit_policies.bump_rate_counter", MagicMock(return_value=(True, 0))
    )
    monkeypatch.setattr("app.core.auth.get_supabase_service_client", MagicMock())
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        id=ADMIN_ID, roles=frozenset(roles), token="t"
    )

    def recorder(request: Request) -> AdminAuditRecorder:
        made = AdminAuditRecorder(ADMIN_ID, MagicMock(), request_id="req-http")
        request.state.admin_audit_recorder = made
        return made

    app.dependency_overrides[get_admin_audit_recorder] = recorder
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("role", ["customer", "vendor", "moderator"])
def test_only_admins_reach_the_routes(monkeypatch: pytest.MonkeyPatch, role: str) -> None:
    client = _client(monkeypatch, role)
    with patch("app.routers.admin_lost_parcel.pay_lost_parcel") as pay:
        assert client.post(ROUTE, json=BODY).status_code == 403
        assert client.get(ROUTE).status_code == 403
    pay.assert_not_called()


@pytest.mark.parametrize(
    "change",
    [
        {"shop_did_not_get_goods_back": False},
        {"shop_did_not_get_goods_back": None},
        {"reason": "stolen"},
        {"amount_ngwee": 0},
        {"amount_ngwee": 450.5},
        {"note": "short"},
        {"extra": 1},
    ],
)
def test_a_bad_request_never_reaches_the_money(
    monkeypatch: pytest.MonkeyPatch, change: dict[str, Any]
) -> None:
    client = _client(monkeypatch, "admin")
    with patch("app.routers.admin_lost_parcel.pay_lost_parcel") as pay:
        assert client.post(ROUTE, json={**BODY, **change}).status_code == 422
    pay.assert_not_called()


def test_the_route_pays_and_counts_as_audited(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, "admin")
    paid = lp.LostParcelPayment("o", "lost", 45_000, 45_000, "2026-12-26", False)
    with patch("app.routers.admin_lost_parcel.pay_lost_parcel", return_value=paid) as pay:
        response = client.post(ROUTE, json=BODY)
    assert response.status_code == 200, response.text
    assert response.json()["paid_ngwee"] == 45_000
    from app.core import ratelimit_policies

    limiter = cast(MagicMock, vars(ratelimit_policies)["bump_rate_counter"])
    assert limiter.call_args.kwargs["scope"] == "write_payment"
    assert pay.call_args.kwargs["superadmin"] is False
    assert pay.call_args.kwargs["admin_user_id"] == ADMIN_ID
    assert pay.call_args.kwargs["request_id"] == "req-http"
