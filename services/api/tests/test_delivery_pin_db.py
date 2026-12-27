# ruff: noqa: F811
"""#1811 part 1: buyer delivery PIN gate, on a real Postgres with every migration applied."""

from __future__ import annotations

import concurrent.futures
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from app.errors import AppError
from app.services.orders import delivery_pin
from app.services.orders.audit import run_sql_script
from app.services.orders.state import (
    SYSTEM_ACTOR_ID,
    ActorRole,
    DeliveryPinRequiredError,
    OrderEvent,
    check_order_transition,
    transition_order,
)
from tests.rls.conftest import PgConn
from tests.test_order_state import (  # noqa: F401  (fixtures)
    ADMIN_ID,
    CUSTOMER_ID,
    VENDOR_ID,
    _insert_order,
    _insert_payment,
    _order_status,
    db,
    db_url_env,
)

pytestmark = pytest.mark.usefixtures("db", "db_url_env", "_pin_flag_on")


def _set_pin_flag(db: PgConn, on: bool) -> None:
    result = db.run(
        f"UPDATE public.feature_flags SET enabled = {str(on).lower()} WHERE flag = 'delivery_pin';"
    )
    assert result.ok, result.error


@pytest.fixture
def _pin_flag_on(db: PgConn) -> Iterator[None]:
    _set_pin_flag(db, True)
    yield
    _set_pin_flag(db, False)


def _shipped_order(db: PgConn, *, fulfilment: str = "delivery", legacy: bool = False) -> str:
    order_id, group_id = str(uuid.uuid4()), str(uuid.uuid4())
    _insert_order(
        db, order_id=order_id, checkout_group_id=group_id, status="shipped", fulfilment=fulfilment
    )
    _insert_payment(db, payment_id=str(uuid.uuid4()), checkout_group_id=group_id, status="success")
    if legacy:
        db.run(f"DELETE FROM public.order_delivery_pins WHERE order_id = '{order_id}';")
    return order_id


def _pin(db: PgConn, order_id: str) -> str:
    result = db.run(f"SELECT pin FROM public.order_delivery_pins WHERE order_id = '{order_id}';")
    assert result.ok and result.rows
    return result.rows[0]


def _wrong(pin: str) -> str:
    return "0000" if pin != "0000" else "1111"


def _delivered_events(db: PgConn, order_id: str) -> int:
    result = db.run(
        f"SELECT count(*) FROM public.order_events WHERE order_id='{order_id}' "
        "AND to_status='delivered';"
    )
    return int(result.rows[0])


def _mark(order_id: str, role: ActorRole, actor: str, **kw: object) -> object:
    return transition_order(
        order_id=order_id,
        event=OrderEvent.MARK_DELIVERED,
        actor_role=role,
        actor_id=actor,
        note="delivered",
        **kw,  # type: ignore[arg-type]
    )


def test_every_new_delivery_order_gets_a_four_digit_pin_and_pickup_does_not(db: PgConn) -> None:
    delivery = _shipped_order(db)
    assert len(_pin(db, delivery)) == 4
    pickup = _shipped_order(db, fulfilment="pickup")
    assert db.run(f"SELECT 1 FROM public.order_delivery_pins WHERE order_id='{pickup}'").rows == []


def test_right_pin_delivers_and_starts_the_clock_once(db: PgConn) -> None:
    order_id = _shipped_order(db)
    out = delivery_pin.deliver_with_pin(
        order_id=order_id,
        pin=_pin(db, order_id),
        actor_role=ActorRole.VENDOR,
        actor_id=VENDOR_ID,
        note="shop delivered",
    )
    assert out.to_status.value == "delivered"
    assert _delivered_events(db, order_id) == 1
    # A second attempt cannot restart the clock.
    with pytest.raises(AppError):
        _mark(order_id, ActorRole.VENDOR, VENDOR_ID)
    assert _delivered_events(db, order_id) == 1


def test_wrong_pin_is_refused_and_counts_down(db: PgConn) -> None:
    order_id = _shipped_order(db)
    bad = _wrong(_pin(db, order_id))
    with pytest.raises(delivery_pin.DeliveryPinInvalidError) as err:
        delivery_pin.deliver_with_pin(
            order_id=order_id, pin=bad, actor_role=ActorRole.VENDOR, actor_id=VENDOR_ID, note="x"
        )
    assert err.value.details["attempts_remaining"] == 4
    assert _order_status(db, order_id) == "shipped"


def test_five_wrong_pins_lock_and_even_the_right_pin_is_refused_while_locked(db: PgConn) -> None:
    order_id = _shipped_order(db)
    pin = _pin(db, order_id)
    for _ in range(4):
        with pytest.raises(delivery_pin.DeliveryPinInvalidError):
            delivery_pin.verify_delivery_pin(order_id, _wrong(pin))
    with pytest.raises(delivery_pin.DeliveryPinLockedError):
        delivery_pin.verify_delivery_pin(order_id, _wrong(pin))
    with pytest.raises(delivery_pin.DeliveryPinLockedError):
        delivery_pin.verify_delivery_pin(order_id, pin)
    assert _order_status(db, order_id) == "shipped"


def test_no_pin_no_delivery_for_vendor_system_and_plain_admin(db: PgConn) -> None:
    order_id = _shipped_order(db)
    for role, actor in (
        (ActorRole.VENDOR, VENDOR_ID),
        (ActorRole.SYSTEM, SYSTEM_ACTOR_ID),
        (ActorRole.ADMIN, ADMIN_ID),
    ):
        with pytest.raises(DeliveryPinRequiredError):
            _mark(order_id, role, actor)
    assert _order_status(db, order_id) == "shipped"
    assert _delivered_events(db, order_id) == 0


def test_check_order_transition_mirrors_the_gate(db: PgConn) -> None:
    order_id = _shipped_order(db)
    with pytest.raises(DeliveryPinRequiredError):
        check_order_transition(
            order_id=order_id, event=OrderEvent.MARK_DELIVERED, actor_role=ActorRole.ADMIN
        )
    check_order_transition(
        order_id=order_id,
        event=OrderEvent.MARK_DELIVERED,
        actor_role=ActorRole.ADMIN,
        delivery_pin_override_reason="buyer phoned, goods received",
    )


def test_admin_override_needs_a_written_reason_and_is_audited(db: PgConn) -> None:
    order_id = _shipped_order(db)
    for bad in ("", "short", "   "):
        with pytest.raises(AppError):
            _mark(order_id, ActorRole.ADMIN, ADMIN_ID, delivery_pin_override_reason=bad)
    with pytest.raises(ValueError):  # only an admin may override
        _mark(order_id, ActorRole.VENDOR, VENDOR_ID, delivery_pin_override_reason="x" * 20)
    _mark(
        order_id,
        ActorRole.ADMIN,
        ADMIN_ID,
        delivery_pin_override_reason="Buyer confirmed by phone the parcel arrived",
    )
    assert _order_status(db, order_id) == "delivered"
    rows = db.run(
        "SELECT after->>'reason' FROM public.audit_log "
        f"WHERE entity_id='{order_id}' AND action='order.delivered_without_pin';"
    ).rows
    assert rows == ["Buyer confirmed by phone the parcel arrived"]
    assert _delivered_events(db, order_id) == 1


def test_an_ordinary_delivery_is_never_audited_as_without_pin(db: PgConn) -> None:
    order_id = _shipped_order(db)
    delivery_pin.deliver_with_pin(
        order_id=order_id,
        pin=_pin(db, order_id),
        actor_role=ActorRole.VENDOR,
        actor_id=VENDOR_ID,
        note="shop delivered",
    )
    assert (
        db.run(
            f"SELECT 1 FROM public.audit_log WHERE entity_id='{order_id}' "
            "AND action='order.delivered_without_pin';"
        ).rows
        == []
    )


def test_wrong_actor_never_burns_a_pin_try(db: PgConn) -> None:
    order_id = _shipped_order(db)
    other_vendor = "44444444-4444-4444-4444-444444444444"
    with pytest.raises(AppError):
        delivery_pin.deliver_with_pin(
            order_id=order_id,
            pin=_wrong(_pin(db, order_id)),
            actor_role=ActorRole.VENDOR,
            actor_id=other_vendor,
            note="x",
        )
    assert db.run(
        f"SELECT failed_attempts FROM public.order_delivery_pins WHERE order_id='{order_id}'"
    ).rows == ["0"]


def test_courier_handover_code_satisfies_the_gate(db: PgConn) -> None:
    order_id = _shipped_order(db)
    assert delivery_pin.verify_delivery_pin(order_id, "", via="handover_code") == "ok"
    _mark(order_id, ActorRole.ADMIN, ADMIN_ID)
    assert _order_status(db, order_id) == "delivered"


def test_legacy_order_without_a_pin_is_not_gated_and_still_auto_confirms(db: PgConn) -> None:
    order_id = _shipped_order(db, legacy=True)
    assert delivery_pin.verify_delivery_pin(order_id, "1234") == "none"
    _mark(order_id, ActorRole.ADMIN, ADMIN_ID)
    assert _order_status(db, order_id) == "delivered"
    out = transition_order(
        order_id=order_id,
        event=OrderEvent.AUTO_CONFIRM,
        actor_role=ActorRole.SYSTEM,
        actor_id=SYSTEM_ACTOR_ID,
        note="auto",
    )
    assert out.to_status.value == "completed"


def test_the_switch_ships_off_and_decides_for_new_orders_only(db: PgConn) -> None:
    migration = Path(__file__).parents[3] / (
        "supabase/migrations/20261224120100_order_delivery_pin.sql"
    )
    assert "('delivery_pin', false," in migration.read_text()

    with_pin = _shipped_order(db)
    _set_pin_flag(db, False)
    without_pin = _shipped_order(db)
    pins = "SELECT count(*) FROM public.order_delivery_pins WHERE order_id = "
    assert db.run(f"{pins}'{without_pin}';").rows == ["0"]
    _mark(without_pin, ActorRole.ADMIN, ADMIN_ID)
    assert _order_status(db, without_pin) == "delivered"
    with pytest.raises(DeliveryPinRequiredError):  # placed while it was on: still gated
        _mark(with_pin, ActorRole.ADMIN, ADMIN_ID)


def test_the_pin_route_cannot_deliver_an_order_that_has_no_pin(db: PgConn) -> None:
    order_id = _shipped_order(db, legacy=True)
    with pytest.raises(AppError) as excinfo:
        delivery_pin.deliver_with_pin(
            order_id=order_id,
            pin="1234",
            actor_role=ActorRole.VENDOR,
            actor_id=VENDOR_ID,
            note="typed anything",
        )
    assert excinfo.value.code == "delivery_pin_not_set"
    assert _order_status(db, order_id) == "shipped"


def test_automatic_release_cannot_skip_an_unverified_pin(db: PgConn) -> None:
    order_id = _shipped_order(db)
    with pytest.raises(DeliveryPinRequiredError):
        transition_order(
            order_id=order_id,
            event=OrderEvent.AUTO_RELEASE,
            actor_role=ActorRole.SYSTEM,
            actor_id=SYSTEM_ACTOR_ID,
            note="auto",
        )
    assert _order_status(db, order_id) == "shipped"


def test_a_waiting_order_does_not_block_the_next_cash_order_in_the_transaction(
    db: PgConn,
) -> None:
    from app.services.pilot_limits import COD_OPEN_ORDER_MARKER, cod_open_order_guard_sql

    db.run("UPDATE public.orders SET cod = false WHERE cod;")
    order_id = _shipped_order(db)
    db.run(f"UPDATE public.orders SET cod = true WHERE id = '{order_id}';")
    # The next checkout is a real, saved one: the guard may read its total.
    group_id = str(uuid.uuid4())
    saved = db.run(
        f"""INSERT INTO public.checkout_groups (id, customer_id, idempotency_key,
              subtotal_ngwee, delivery_fee_ngwee, total_ngwee, status, contact_phone)
            VALUES ('{group_id}', '{CUSTOMER_ID}', 'chk-{group_id}', 100, 0, 100,
              'pending', '+260970000001');"""
    )
    assert saved.ok, saved.error
    guard = "BEGIN;\n" + cod_open_order_guard_sql(f"'{CUSTOMER_ID}'", f"'{group_id}'") + "ROLLBACK;"
    assert COD_OPEN_ORDER_MARKER in str(db.run(guard).error)
    db.run(
        "UPDATE public.order_delivery_pins SET admin_review_at = now() "
        f"WHERE order_id = '{order_id}';"
    )
    result = db.run(guard)
    assert result.ok, result.error


@pytest.mark.parametrize("roles", [{"rbac_logistics"}, {"moderator"}, {"vendor"}])
def test_only_a_full_admin_may_deliver_without_the_pin(roles: set[str]) -> None:
    from app.core.auth import CurrentUser, require_full_admin_for_pin_override

    reason = "Buyer confirmed by phone the parcel arrived"
    limited = CurrentUser(id=ADMIN_ID, roles=frozenset(roles), token="t")
    require_full_admin_for_pin_override(limited, None)  # nothing to refuse
    with pytest.raises(AppError) as excinfo:
        require_full_admin_for_pin_override(limited, reason)
    assert excinfo.value.http_status == 403
    for role in ("admin", "superadmin"):
        require_full_admin_for_pin_override(
            CurrentUser(id=ADMIN_ID, roles=frozenset({role}), token="t"), reason
        )


@pytest.mark.parametrize("role", ["rbac_finance", "admin", "superadmin"])
@pytest.mark.parametrize("decision", ["release", "partial_refund", "full_refund"])
def test_a_dispute_pays_the_shop_without_a_pin_only_by_a_full_admin(
    db: PgConn, role: str, decision: str
) -> None:
    from app.core.auth import CurrentUser
    from app.routers.admin_disputes import _require_full_admin_to_pay_without_pin

    order_id = _shipped_order(db)
    user = CurrentUser(id=ADMIN_ID, roles=frozenset({role}), token="t")
    if role == "rbac_finance" and decision != "full_refund":
        with pytest.raises(AppError) as excinfo:
            _require_full_admin_to_pay_without_pin(user, order_id=order_id, decision=decision)  # type: ignore[arg-type]
        assert excinfo.value.http_status == 403
        db.run(
            "UPDATE public.order_delivery_pins SET verified_at = now() "
            f"WHERE order_id = '{order_id}';"
        )
    _require_full_admin_to_pay_without_pin(user, order_id=order_id, decision=decision)  # type: ignore[arg-type]


def test_only_the_buyer_can_read_the_pin(db: PgConn) -> None:
    order_id = _shipped_order(db)
    assert delivery_pin.get_buyer_pin(order_id, CUSTOMER_ID) == _pin(db, order_id)
    assert delivery_pin.get_buyer_pin(order_id, VENDOR_ID) is None
    assert delivery_pin.get_buyer_pin(order_id, ADMIN_ID) is None


def test_parallel_pin_tries_cannot_beat_the_lockout(db: PgConn) -> None:
    order_id = _shipped_order(db)
    bad = _wrong(_pin(db, order_id))

    def attempt() -> str:
        try:
            delivery_pin.verify_delivery_pin(order_id, bad)
        except delivery_pin.DeliveryPinLockedError:
            return "locked"
        except delivery_pin.DeliveryPinInvalidError:
            return "invalid"
        return "ok"

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: attempt(), range(8)))
    assert results.count("invalid") == 4 and results.count("locked") == 4


# ---- King 25 Dec: lifetime wrong-try limit, admin queue, buyer-only, never logged, deleted ----


def _row(db: PgConn, order_id: str) -> list[str]:
    return db.run(
        "SELECT total_failed_attempts, admin_review_at IS NOT NULL "
        f"FROM public.order_delivery_pins WHERE order_id='{order_id}';"
    ).rows


def _burn_tries(order_id: str, pin: str, db: PgConn, n: int) -> None:
    """Make ``n`` wrong tries, clearing the 15-minute lock between rounds of five."""
    for _ in range(n):
        db.run(
            f"UPDATE public.order_delivery_pins SET locked_until=NULL WHERE order_id='{order_id}'"
        )
        try:
            delivery_pin.verify_delivery_pin(order_id, _wrong(pin))
        except (delivery_pin.DeliveryPinInvalidError, delivery_pin.DeliveryPinLockedError):
            pass


def test_fifteen_lifetime_wrong_tries_send_the_order_to_an_admin(db: PgConn) -> None:
    order_id = _shipped_order(db)
    pin = _pin(db, order_id)
    _burn_tries(order_id, pin, db, 14)
    # Until the limit, the buyer can still read their PIN.
    assert delivery_pin.get_buyer_pin(order_id, CUSTOMER_ID) == pin
    assert delivery_pin.awaits_admin(order_id) is False
    assert db.run(
        f"SELECT total_failed_attempts FROM public.order_delivery_pins WHERE order_id='{order_id}'"
    ).rows == ["14"]
    db.run(f"UPDATE public.order_delivery_pins SET locked_until=NULL WHERE order_id='{order_id}'")
    with pytest.raises(delivery_pin.DeliveryPinReviewError):
        delivery_pin.verify_delivery_pin(order_id, _wrong(pin))
    # From now on even the right PIN is refused: only an admin can settle it.
    with pytest.raises(delivery_pin.DeliveryPinReviewError):
        delivery_pin.verify_delivery_pin(order_id, pin)
    with pytest.raises(delivery_pin.DeliveryPinReviewError):
        delivery_pin.deliver_with_pin(
            order_id=order_id, pin=pin, actor_role=ActorRole.VENDOR, actor_id=VENDOR_ID, note="x"
        )
    assert _order_status(db, order_id) == "shipped"
    # The buyer is no longer shown a PIN that can't work, and the page can say why.
    assert delivery_pin.get_buyer_pin(order_id, CUSTOMER_ID) is None
    assert delivery_pin.awaits_admin(order_id) is True
    assert delivery_pin.awaits_admin(_shipped_order(db)) is False
    assert db.run(
        f"SELECT 1 FROM public.audit_log WHERE entity_id='{order_id}' "
        "AND action='order.delivery_pin_admin_review';"
    ).rows == ["1"]
    queue = db.run(
        f"SELECT reason FROM public.delivery_pin_admin_queue WHERE order_id='{order_id}';"
    ).rows
    assert queue == ["wrong_tries_limit"]
    # The admin override with a written reason still works, and clears the PIN row.
    _mark(
        order_id,
        ActorRole.ADMIN,
        ADMIN_ID,
        delivery_pin_override_reason="Buyer confirmed by phone the parcel arrived",
    )
    assert _order_status(db, order_id) == "delivered"


def test_shipped_for_seven_days_without_pin_lands_in_the_admin_queue(db: PgConn) -> None:
    fresh, old = _shipped_order(db), _shipped_order(db)
    for oid, age in ((fresh, "6 days"), (old, "8 days")):
        db.run(
            "INSERT INTO public.order_events (id, order_id, from_status, to_status, created_at) "
            f"VALUES ('{uuid.uuid4()}', '{oid}', 'confirmed', 'shipped', now() - interval '{age}');"
        )
    rows = db.run(
        "SELECT order_id || ':' || reason FROM public.delivery_pin_admin_queue "
        f"WHERE order_id IN ('{fresh}','{old}');"
    ).rows
    assert rows == [f"{old}:shipped_7_days"]


def test_seven_days_without_pin_is_held_not_auto_paid(db: PgConn) -> None:
    from datetime import UTC, datetime, timedelta

    from app.services.escrow.release import evaluate_release_rules

    now = datetime.now(UTC)
    kwargs = dict(
        status="shipped",
        cod=False,
        has_open_dispute=False,
        already_released=False,
        buyer_confirmed=False,
        delivered_at=None,
        shipped_at=now - timedelta(days=8),
        release_after_delivered_hours=48,
        release_after_shipped_days=7,
        now=now,
    )
    assert evaluate_release_rules(**kwargs, delivery_pin_unverified=True)[0] == "held"  # type: ignore[arg-type]
    # Legacy orders (no PIN) keep the old fallback.
    assert evaluate_release_rules(**kwargs)[0] == "released"  # type: ignore[arg-type]


def test_auto_release_candidates_skip_orders_with_an_unverified_pin(db: PgConn) -> None:
    from app.routers.internal_order_jobs import _list_auto_release_candidates

    pinned, legacy = _shipped_order(db), _shipped_order(db, legacy=True)
    for oid in (pinned, legacy):
        db.run(
            "INSERT INTO public.order_events (id, order_id, from_status, to_status, created_at) "
            f"VALUES ('{uuid.uuid4()}', '{oid}', 'confirmed', 'shipped', "
            "now() - interval '9 days');"
        )
    from datetime import UTC, datetime

    ids = _list_auto_release_candidates(limit=500, cursor=None, now=datetime.now(UTC))
    assert pinned not in ids
    assert legacy in ids


@pytest.mark.parametrize("target", ["delivered", "completed", "cancelled"])
def test_pin_row_is_deleted_when_the_order_leaves_delivery(db: PgConn, target: str) -> None:
    order_id = _shipped_order(db)
    assert len(_pin(db, order_id)) == 4
    db.run(f"UPDATE public.orders SET status='{target}' WHERE id='{order_id}';")
    assert (
        db.run(f"SELECT 1 FROM public.order_delivery_pins WHERE order_id='{order_id}'").rows == []
    )
    assert delivery_pin.get_buyer_pin(order_id, CUSTOMER_ID) is None


def test_pin_is_gone_after_a_real_delivery(db: PgConn) -> None:
    order_id = _shipped_order(db)
    delivery_pin.deliver_with_pin(
        order_id=order_id,
        pin=_pin(db, order_id),
        actor_role=ActorRole.VENDOR,
        actor_id=VENDOR_ID,
        note="shop delivered",
    )
    assert (
        db.run(f"SELECT 1 FROM public.order_delivery_pins WHERE order_id='{order_id}'").rows == []
    )
    assert delivery_pin.get_buyer_pin(order_id, CUSTOMER_ID) is None


def test_nobody_but_the_buyer_reads_the_pin(db: PgConn) -> None:
    order_id = _shipped_order(db)
    pin = _pin(db, order_id)
    stranger = "99999999-9999-9999-9999-999999999999"
    for who in (
        VENDOR_ID,
        ADMIN_ID,
        SYSTEM_ACTOR_ID,
        stranger,
    ):  # shop, admin, rider/system, other customer
        assert delivery_pin.get_buyer_pin(order_id, who) is None
    assert delivery_pin.get_buyer_pin(order_id, CUSTOMER_ID) == pin
    # Database roles used by the browser clients cannot read the table at all.
    for role in ("anon", "authenticated"):
        res = db.run(f"SET LOCAL ROLE {role}; SELECT pin FROM public.order_delivery_pins;")
        assert not res.ok or res.rows == []
        res = db.run(f"SET LOCAL ROLE {role}; SELECT * FROM public.delivery_pin_admin_queue;")
        assert not res.ok


def test_no_other_response_model_carries_a_pin() -> None:
    from app.main import create_app

    schemas = create_app().openapi()["components"]["schemas"]
    with_pin = {
        name
        for name, schema in schemas.items()
        if any(prop.lower() in {"pin", "delivery_pin"} for prop in schema.get("properties", {}))
    }
    # DeliveryPinOut is the buyer-only read; the shop's entry form takes a PIN, never returns one.
    # Other PINs (pickup, tickets) are separate features; only order/dispatch models matter here.
    order_side = {n for n in with_pin if any(k in n for k in ("Order", "Delivery", "Dispatch"))}
    assert order_side == {"DeliveryPinOut", "DeliveryPinIn"}


def test_the_pin_never_reaches_logs_or_error_text(
    db: PgConn, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    order_id = _shipped_order(db)
    pin = _pin(db, order_id)
    typed = _wrong(pin)
    caplog.set_level(0)
    errors: list[str] = []
    for _ in range(5):
        try:
            delivery_pin.deliver_with_pin(
                order_id=order_id,
                pin=typed,
                actor_role=ActorRole.VENDOR,
                actor_id=VENDOR_ID,
                note="x",
            )
        except AppError as exc:
            errors.append(f"{exc} {getattr(exc, 'details', '')}")
    assert delivery_pin.get_buyer_pin(order_id, CUSTOMER_ID) == pin
    db.run(f"UPDATE public.order_delivery_pins SET locked_until=NULL WHERE order_id='{order_id}'")
    delivery_pin.deliver_with_pin(
        order_id=order_id, pin=pin, actor_role=ActorRole.VENDOR, actor_id=VENDOR_ID, note="ok"
    )
    out = capfd.readouterr()
    haystack = "\n".join([caplog.text, out.out, out.err, *errors])
    assert (
        f"'{pin}'" not in haystack and f'"{pin}"' not in haystack and f"pin={pin}" not in haystack
    )
    assert not any(pin == tok for tok in haystack.replace(",", " ").split())
    # The audit trail never stores the PIN either.
    audit = db.run(
        "SELECT coalesce(string_agg(coalesce(after::text,'') || coalesce(before::text,''),' '),'') "
        f"FROM public.audit_log WHERE entity_id='{order_id}';"
    ).rows
    assert all(pin not in row.replace(order_id, "") for row in audit)


def test_a_failed_pin_lookup_holds_and_never_pays(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail closed: if the PIN row cannot be read, the order is treated as unverified."""
    from app.services.escrow import release
    from app.services.orders import state
    from app.services.orders.audit import SqlResult

    boom = SqlResult(ok=False, rows=[], error="connection lost")
    monkeypatch.setattr(release, "run_sql_script", lambda _s: boom)
    monkeypatch.setattr(state, "run_sql_script", lambda _s: boom)
    assert release.delivery_pin_unverified(str(uuid.uuid4())) is True
    assert state.delivery_pin_unverified(str(uuid.uuid4())) is True


def test_sentry_never_attaches_local_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 500 while a PIN is being typed must not ship the request body in frame variables."""
    import sentry_sdk
    from app.core import sentry as sentry_mod

    seen: dict[str, object] = {}
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: seen.update(kw))
    monkeypatch.setattr(sentry_sdk, "set_tag", lambda *a, **k: None)

    class _S:
        sentry_dsn = "https://k@example.invalid/1"
        sentry_release = "r"
        git_sha = ""
        sentry_environment = "test"
        env = "test"
        sentry_sample_rate = 1.0
        sentry_traces_sample_rate = 0.0

    assert sentry_mod.init_sentry(_S()) is True  # type: ignore[arg-type]
    assert seen["include_local_variables"] is False


def test_typed_pin_is_a_bound_parameter_never_sql_text(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed or timed-out statement is logged by Postgres with its text, so no PIN in it."""
    order_id = _shipped_order(db)
    real = run_sql_script
    seen: list[tuple[str, object]] = []

    def spy(script: str, params: object = None) -> object:
        seen.append((script, params))
        return real(script, params)  # type: ignore[arg-type]

    monkeypatch.setattr(delivery_pin, "run_sql_script", spy)
    typed = "73'9%s"  # quotes and a placeholder-looking value must stay data
    with pytest.raises(delivery_pin.DeliveryPinInvalidError):
        delivery_pin.verify_delivery_pin(order_id, typed)
    script, params = seen[-1]
    assert typed not in script and "73" not in script.replace(order_id, "")
    assert params == (typed, "pin")


def test_failed_verification_error_text_has_no_pin(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.orders.audit import SqlResult

    monkeypatch.setattr(
        delivery_pin,
        "run_sql_script",
        lambda _s, _p=None: SqlResult(ok=False, rows=[], error="statement: ... '4827' ..."),
    )
    with pytest.raises(RuntimeError) as err:
        delivery_pin.verify_delivery_pin(str(uuid.uuid4()), "4827")
    assert "4827" not in str(err.value)


# ---- What the shop's order page is told (#1811 screens) ----


def test_shop_pin_state_follows_the_pin_row_and_never_reads_the_pin(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    legacy = _shipped_order(db, legacy=True)
    assert delivery_pin.shop_pin_state(legacy) == "none"
    order_id = _shipped_order(db)
    seen: list[str] = []

    def spy(script: str, params: object = None) -> object:
        seen.append(script)
        return run_sql_script(script)

    monkeypatch.setattr(delivery_pin, "run_sql_script", spy)
    assert delivery_pin.shop_pin_state(order_id) == "open"
    assert "pin," not in seen[0] and "p.pin" not in seen[0] and "*" not in seen[0]
    monkeypatch.undo()

    db.run(
        "UPDATE public.order_delivery_pins SET admin_review_at = now() "
        f"WHERE order_id = '{order_id}';"
    )
    assert delivery_pin.shop_pin_state(order_id) == "review"
    # The PIN matched but the delivery step failed: the shop must still be able to finish.
    db.run(
        "UPDATE public.order_delivery_pins SET verified_at = now(), verified_via = 'pin', "
        f"admin_review_at = NULL WHERE order_id = '{order_id}';"
    )
    assert delivery_pin.shop_pin_state(order_id) == "open"
    db.run(f"UPDATE public.orders SET status = 'delivered' WHERE id = '{order_id}';")
    assert delivery_pin.shop_pin_state(order_id) == "none"


def test_buyer_pin_answer_is_never_stored_and_is_a_404_for_anyone_else(db: PgConn) -> None:
    from app.core.auth import CurrentUser
    from app.routers.order_delivery import get_buyer_delivery_pin
    from fastapi import Response

    order_id = _shipped_order(db)

    def ask(user_id: str) -> tuple[str | None, str | None]:
        response = Response()
        user = CurrentUser(id=user_id, roles=frozenset({"customer"}), token="t")
        out = get_buyer_delivery_pin(order_id, response, user)
        return out.pin, response.headers.get("cache-control")

    assert ask(CUSTOMER_ID) == (_pin(db, order_id), "private, no-store")
    with pytest.raises(AppError) as excinfo:
        ask("99999999-9999-9999-9999-999999999999")
    assert excinfo.value.http_status == 404


@pytest.mark.parametrize("courier_flag", [True, False])
@pytest.mark.parametrize(
    ("dispatch", "picked_up", "shop_delivers"),
    [
        (None, False, True),
        ("cancelled", False, True),
        ("failed", False, True),  # no rider came: the parcel never left the shop
        ("accepted", False, False),
        ("picked_up", True, False),
        ("failed", True, False),  # a rider had it: re-sent or returned by Convergeo
    ],
)
def test_buyer_and_shop_always_agree_on_who_delivers(
    db: PgConn, dispatch: str | None, picked_up: bool, shop_delivers: bool, courier_flag: bool
) -> None:
    """The buyer sees a PIN exactly when the shop can use it, however the courier flag moves."""
    from app.core.auth import CurrentUser
    from app.routers.order_delivery import (
        DeliveryPinIn,
        get_buyer_delivery_pin,
        vendor_mark_delivered_with_pin,
    )
    from app.routers.vendor_orders import courier_delivers_order
    from fastapi import Response

    order_id = _shipped_order(db)
    pin = _pin(db, order_id)
    if dispatch is not None:
        partner_id = str(uuid.uuid4())
        made = db.run(
            "INSERT INTO public.courier_partners (id, name, contact_email) "
            f"VALUES ('{partner_id}', 'Rider {partner_id[:8]}', 'riders@example.com'); "
            "INSERT INTO public.privacy_consents (user_id, purpose, version, granted, source) "
            f"VALUES ('{CUSTOMER_ID}', 'delivery_partner_share', '2026-11-13', true, 'checkout'); "
            "INSERT INTO public.dispatch_requests "
            "(order_id, courier_partner_id, status, picked_up_at) "
            f"VALUES ('{order_id}', '{partner_id}', '{dispatch}', "
            f"{'now()' if picked_up else 'NULL'});"
        )
        assert made.ok, made.error
    before = db.run("SELECT enabled FROM public.feature_flags WHERE flag = 'courier_dispatch';")
    db.run(
        f"UPDATE public.feature_flags SET enabled = {str(courier_flag).lower()} "
        "WHERE flag = 'courier_dispatch';"
    )
    try:
        buyer = CurrentUser(id=CUSTOMER_ID, roles=frozenset({"customer"}), token="t")
        owner = db.run(
            "SELECT v.owner_user_id FROM public.vendors v JOIN public.orders o "
            f"ON o.vendor_id = v.id WHERE o.id = '{order_id}';"
        ).rows[0]
        shop = CurrentUser(id=owner, roles=frozenset({"vendor"}), token="t")
        assert courier_delivers_order(order_id) is not shop_delivers
        seen = get_buyer_delivery_pin(order_id, Response(), buyer).pin
        assert seen == (pin if shop_delivers else None)
        if shop_delivers:
            out = vendor_mark_delivered_with_pin(order_id, DeliveryPinIn(pin=pin), shop)
            assert out.status == "delivered"
        else:
            with pytest.raises(AppError) as excinfo:
                vendor_mark_delivered_with_pin(order_id, DeliveryPinIn(pin=pin), shop)
            assert excinfo.value.code == "delivery_by_courier"
            assert _order_status(db, order_id) == "shipped"
    finally:
        old = "true" if before.rows and before.rows[0] in {"t", "true"} else "false"
        db.run(f"UPDATE public.feature_flags SET enabled = {old} WHERE flag = 'courier_dispatch';")


def test_a_failed_courier_lookup_gives_nobody_a_pin(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.routers import vendor_orders
    from app.services.orders.audit import SqlResult

    order_id = _shipped_order(db)
    assert vendor_orders.courier_delivers_order(order_id) is False
    monkeypatch.setattr(
        vendor_orders, "run_sql_script", lambda _s: SqlResult(ok=False, rows=[], error="down")
    )
    assert vendor_orders.courier_delivers_order(order_id) is True


def test_the_buyers_page_learns_that_the_pin_is_dead_unless_a_courier_delivers(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.auth import CurrentUser
    from app.routers import order_delivery
    from fastapi import Response

    order_id = _shipped_order(db)
    pin = _pin(db, order_id)
    buyer = CurrentUser(id=CUSTOMER_ID, roles=frozenset({"customer"}), token="t")

    def read() -> tuple[str | None, bool]:
        out = order_delivery.get_buyer_delivery_pin(order_id, Response(), buyer)
        return out.pin, out.needs_review

    monkeypatch.setattr(order_delivery, "courier_delivers_order", lambda _order_id: False)
    assert read() == (pin, False)
    _burn_tries(order_id, pin, db, 14)
    db.run(f"UPDATE public.order_delivery_pins SET locked_until=NULL WHERE order_id='{order_id}'")
    with pytest.raises(delivery_pin.DeliveryPinReviewError):
        delivery_pin.verify_delivery_pin(order_id, _wrong(pin))
    assert read() == (None, True)
    # The courier's own code still works, so this buyer must not be told anything is wrong.
    monkeypatch.setattr(order_delivery, "courier_delivers_order", lambda _order_id: True)
    assert read() == (None, False)
