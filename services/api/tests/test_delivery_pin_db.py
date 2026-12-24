# ruff: noqa: F811
"""#1811 part 1: buyer delivery PIN gate, on a real Postgres with every migration applied."""

from __future__ import annotations

import concurrent.futures
import uuid

import pytest
from app.errors import AppError
from app.services.orders import delivery_pin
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

pytestmark = pytest.mark.usefixtures("db", "db_url_env")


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
        with pytest.raises(ValueError):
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
