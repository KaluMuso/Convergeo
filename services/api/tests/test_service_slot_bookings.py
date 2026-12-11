"""Appointment slot booking — pure slot math + DB transitions."""

# ruff: noqa: F811
from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import date, datetime, timedelta
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

import psycopg
import pytest
from app.deps import get_supabase_client
from app.errors import AppError
from app.main import create_app
from app.services.booking.flags import booking_slots_live, require_booking_slots_live
from app.services.booking.slots import DayHours, SlotBookingConfig, SlotOccupancy, available_slots
from app.services.booking.store import (
    create_booking_request,
    expire_booking_request,
    list_available_slots,
    transition_booking_request,
)
from fastapi.testclient import TestClient
from tests.rls.conftest import PgConn
from tests.test_ticket_purchase import (  # noqa: F401
    CUSTOMER_A,
    CUSTOMER_B,
    SHOP_B,
    db,
)

# Lane C-T6 (O6): double-book gap tests B1–B10 (B2-test-gaps.md).
VENDOR_A_OWNER = "33333333-3333-3333-3333-333333333333"
CUSTOMER_C = "55555555-5555-5555-5555-555555555555"
CUSTOMER_D = "77777777-7777-7777-7777-777777777777"

TZ = ZoneInfo("Africa/Lusaka")
HOURS = [DayHours(day=0, open="09:00", close="17:00")]
BASE_CFG = SlotBookingConfig(
    slot_step_min=60,
    buffer_min=0,
    lead_time_min=0,
    horizon_days=7,
    capacity_per_slot=1,
)


def _next_monday(*, weeks_ahead: int = 2) -> date:
    base = datetime.now(TZ).date() + timedelta(weeks=weeks_ahead)
    while base.weekday() != 0:
        base += timedelta(days=1)
    return base


def _freeze(day: date, hour: int) -> datetime:
    return datetime.combine(day, datetime.min.time(), tzinfo=TZ).replace(hour=hour)


def test_available_slots_closed_date_excluded() -> None:
    day = _next_monday()
    now = _freeze(day, 8)
    slots = available_slots(
        now=now,
        tz=TZ,
        hours=HOURS,
        closed_dates={day},
        duration_min=60,
        config=BASE_CFG,
        occupancies=[],
        range_start=day,
        range_end=day,
    )
    assert slots == []


def test_available_slots_lead_time_and_horizon() -> None:
    day = _next_monday()
    now = _freeze(day, 10)
    cfg = SlotBookingConfig(
        slot_step_min=60,
        buffer_min=0,
        lead_time_min=120,
        horizon_days=2,
        capacity_per_slot=1,
    )
    slots = available_slots(
        now=now,
        tz=TZ,
        hours=HOURS,
        closed_dates=set(),
        duration_min=60,
        config=cfg,
        occupancies=[],
    )
    starts = [s.astimezone(TZ).hour for s, _ in slots]
    assert 9 not in starts and 10 not in starts
    assert 12 in starts
    last_day = max(s.date() for s, _ in slots)
    assert last_day <= (now.date() + timedelta(days=2))


def test_available_slots_buffer_between_appointments() -> None:
    day = _next_monday()
    now = _freeze(day, 8)
    cfg = SlotBookingConfig(
        slot_step_min=60,
        buffer_min=30,
        lead_time_min=0,
        horizon_days=1,
        capacity_per_slot=1,
    )
    occ = [
        SlotOccupancy(
            slot_start=_freeze(day, 10),
            slot_end=_freeze(day, 11),
            status="confirmed",
        )
    ]
    slots = available_slots(
        now=now,
        tz=TZ,
        hours=HOURS,
        closed_dates=set(),
        duration_min=60,
        config=cfg,
        occupancies=occ,
    )
    starts = {s.astimezone(TZ) for s, _ in slots}
    assert _freeze(day, 11) not in starts
    assert _freeze(day, 12) in starts


def test_overlapping_windows_reduce_capacity() -> None:
    day = _next_monday()
    now = _freeze(day, 8)
    occ = [
        SlotOccupancy(
            slot_start=_freeze(day, 10),
            slot_end=_freeze(day, 11),
            status="confirmed",
        )
    ]
    cfg = SlotBookingConfig(
        slot_step_min=30,
        buffer_min=0,
        lead_time_min=0,
        horizon_days=1,
        capacity_per_slot=1,
    )
    slots = available_slots(
        now=now,
        tz=TZ,
        hours=HOURS,
        closed_dates=set(),
        duration_min=60,
        config=cfg,
        occupancies=occ,
    )
    assert not any(s.hour == 10 and s.minute == 30 for s, _ in slots)


def test_o6_b1_duration_longer_than_open_window() -> None:
    """O6-B1: service duration longer than the open window yields no slots."""
    day = _next_monday()
    now = _freeze(day, 8)
    short_hours = [DayHours(day=0, open="09:00", close="09:45")]
    slots = available_slots(
        now=now,
        tz=TZ,
        hours=short_hours,
        closed_dates=set(),
        duration_min=60,
        config=BASE_CFG,
        occupancies=[],
        range_start=day,
        range_end=day,
    )
    assert slots == []


def test_expired_unswept_request_does_not_block_slots() -> None:
    day = _next_monday()
    now = _freeze(day, 8)
    past = now - timedelta(hours=1)
    occ = [
        SlotOccupancy(
            slot_start=_freeze(day, 10),
            slot_end=_freeze(day, 11),
            status="requested",
            expires_at=past,
        )
    ]
    slots = available_slots(
        now=now,
        tz=TZ,
        hours=HOURS,
        closed_dates=set(),
        duration_min=60,
        config=BASE_CFG,
        occupancies=occ,
    )
    assert any(s == _freeze(day, 10) for s, _ in slots)


def test_declined_occupancy_does_not_block_slot() -> None:
    day = _next_monday()
    now = _freeze(day, 8)
    occ = [
        SlotOccupancy(
            slot_start=_freeze(day, 10),
            slot_end=_freeze(day, 11),
            status="declined",
        )
    ]
    slots = available_slots(
        now=now,
        tz=TZ,
        hours=HOURS,
        closed_dates=set(),
        duration_min=60,
        config=BASE_CFG,
        occupancies=occ,
    )
    assert any(s == _freeze(day, 10) for s, _ in slots)


def test_booking_slots_live_flag_fails_closed() -> None:
    client = MagicMock()
    client.client.table.return_value.select.return_value.eq.return_value.maybe_single.return_value.execute.side_effect = RuntimeError(
        "down"
    )
    wrap = MagicMock(client=client)
    assert booking_slots_live(wrap) is False
    with pytest.raises(AppError) as exc:
        require_booking_slots_live(wrap)
    assert exc.value.http_status == 404


def _vendor_owner(db: PgConn) -> str:
    return db.run(f"SELECT owner_user_id FROM public.vendors WHERE id = '{SHOP_B}'").rows[0]


def _ensure_extra_customers(db: PgConn) -> None:
    for cid, phone, name in (
        (CUSTOMER_C, "+260971000099", "Customer C"),
        (CUSTOMER_D, "+260971000088", "Customer D"),
    ):
        db.run(
            "INSERT INTO public.profiles (id, phone, display_name) "
            f"VALUES ('{cid}', '{phone}', '{name}') ON CONFLICT (id) DO NOTHING"
        )
        db.run(
            "INSERT INTO public.user_roles (user_id, role) "
            f"VALUES ('{cid}', 'customer') ON CONFLICT (user_id, role) DO NOTHING"
        )


def _slot_service(
    db: PgConn,
    *,
    capacity: int = 1,
    buffer_min: int = 0,
    lead_time_min: int = 0,
    slot_step_min: int = 60,
) -> tuple[str, date]:
    sid = str(uuid.uuid4())
    day = _next_monday()
    attrs = json.dumps({"hours": [{"day": 0, "open": "09:00", "close": "17:00"}]})
    db.run(
        "INSERT INTO public.services (id, vendor_id, category, title, status, attributes) "
        f"VALUES ('{sid}', '{SHOP_B}', 'beauty', 'Salon', 'active', '{attrs}'::jsonb)"
    )
    db.run(
        "INSERT INTO public.service_booking_configs "
        "(service_id, vendor_id, enabled, slot_step_min, buffer_min, lead_time_min, "
        "horizon_days, capacity_per_slot, request_ttl_min) "
        f"VALUES ('{sid}', '{SHOP_B}', true, {slot_step_min}, {buffer_min}, {lead_time_min}, 7, {capacity}, 240)"
    )
    return sid, day


def _slot_window(sid: str, day: date) -> tuple[datetime, datetime]:
    slots = list_available_slots(
        service_id=sid,
        package_id=None,
        from_date=day,
        to_date=day,
        now=_freeze(day, 8),
    )
    assert slots, "expected at least one slot"
    return slots[0]


def test_capacity_one_second_confirm_rejected(db: PgConn) -> None:
    sid, day = _slot_service(db, capacity=1)
    start, end = _slot_window(sid, day)
    key_a, key_b = uuid.uuid4().hex, uuid.uuid4().hex
    a = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=key_a,
        slot_start=start,
        slot_end=end,
        now=_freeze(day, 8),
    )
    b = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_B,
        idempotency_key=key_b,
        slot_start=start,
        slot_end=end,
        now=_freeze(day, 8),
    )
    owner = _vendor_owner(db)
    transition_booking_request(booking_id=a.id, to="confirmed", actor_id=owner)
    with pytest.raises(AppError) as exc:
        transition_booking_request(booking_id=b.id, to="confirmed", actor_id=owner)
    assert exc.value.details.get("message_key") == "services.slotBooking.errors.capacityExceeded"


def test_overlapping_slots_second_confirm_rejected(db: PgConn) -> None:
    sid, day = _slot_service(db, capacity=1, slot_step_min=30)
    start_a, end_a = _freeze(day, 10), _freeze(day, 11)
    start_b, end_b = _freeze(day, 10).replace(minute=30), _freeze(day, 11).replace(minute=30)
    owner = _vendor_owner(db)
    a = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start_a,
        slot_end=end_a,
        now=_freeze(day, 8),
    )
    b = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_B,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start_b,
        slot_end=end_b,
        now=_freeze(day, 8),
    )
    transition_booking_request(booking_id=a.id, to="confirmed", actor_id=owner)
    with pytest.raises(AppError) as exc:
        transition_booking_request(booking_id=b.id, to="confirmed", actor_id=owner)
    assert exc.value.details.get("message_key") == "services.slotBooking.errors.capacityExceeded"


def test_confirm_with_buffer_ignores_own_row(db: PgConn) -> None:
    sid, day = _slot_service(db, capacity=1, buffer_min=30)
    start, end = _slot_window(sid, day)
    req = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(day, 8),
    )
    transition_booking_request(booking_id=req.id, to="confirmed", actor_id=_vendor_owner(db))


def test_repeat_confirm_forbidden_for_non_vendor(db: PgConn) -> None:
    sid, day = _slot_service(db)
    start, end = _slot_window(sid, day)
    req = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(day, 8),
    )
    owner = _vendor_owner(db)
    transition_booking_request(booking_id=req.id, to="confirmed", actor_id=owner)
    with pytest.raises(AppError) as exc:
        transition_booking_request(booking_id=req.id, to="confirmed", actor_id=CUSTOMER_A)
    assert exc.value.http_status == 403


def test_open_request_cap_per_customer_service(db: PgConn) -> None:
    sid, day = _slot_service(db)
    start, end = _slot_window(sid, day)
    create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(day, 8),
    )
    slots = list_available_slots(
        service_id=sid,
        package_id=None,
        from_date=day,
        to_date=day,
        now=_freeze(day, 8),
    )
    assert len(slots) >= 2
    other_start, other_end = slots[1]
    with pytest.raises(AppError) as exc:
        create_booking_request(
            service_id=sid,
            customer_id=CUSTOMER_A,
            idempotency_key=uuid.uuid4().hex,
            slot_start=other_start,
            slot_end=other_end,
            now=_freeze(day, 8),
        )
    assert exc.value.details.get("message_key") == "services.slotBooking.errors.alreadyRequested"


def test_expiry_capped_by_slot_start(db: PgConn) -> None:
    sid, day = _slot_service(db)
    start, end = _slot_window(sid, day)
    now = _freeze(day, 8)
    req = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=now,
    )
    assert req.expires_at <= start


def test_expired_unswept_does_not_block_confirm_peer(db: PgConn) -> None:
    sid, day = _slot_service(db, capacity=1)
    start, end = _slot_window(sid, day)
    stale = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(day, 8),
    )
    db.run(
        f"UPDATE public.service_booking_requests SET expires_at = timezone('utc', now()) - interval '1 minute' "
        f"WHERE id = '{stale.id}'"
    )
    fresh = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_B,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(day, 8),
    )
    transition_booking_request(booking_id=fresh.id, to="confirmed", actor_id=_vendor_owner(db))


def test_concurrent_confirm_only_one_succeeds(db: PgConn) -> None:
    sid, day = _slot_service(db, capacity=1)
    start, end = _slot_window(sid, day)
    owner = _vendor_owner(db)
    a = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(day, 8),
    )
    b = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_B,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(day, 8),
    )
    outcomes: list[object] = []

    def confirm(bid: str) -> None:
        try:
            outcomes.append(
                transition_booking_request(booking_id=bid, to="confirmed", actor_id=owner)
            )
        except AppError as exc:
            outcomes.append(exc)

    with psycopg.connect(db.dsn, autocommit=False) as holder:
        holder.execute(
            "SELECT 1 FROM public.service_booking_configs WHERE service_id = %s FOR UPDATE",
            (sid,),
        )
        threads = [threading.Thread(target=confirm, args=(bid,)) for bid in (a.id, b.id)]
        for thread in threads:
            thread.start()
        time.sleep(0.2)
        holder.rollback()
    for thread in threads:
        thread.join(timeout=30)
    errors = [o for o in outcomes if isinstance(o, AppError)]
    successes = [o for o in outcomes if not isinstance(o, AppError)]
    assert len(successes) == 1 and len(errors) == 1


def test_o6_b2_two_customers_can_request_same_slot_before_confirm(db: PgConn) -> None:
    """O6-B2: same-slot concurrent booking requests (requested) are allowed until confirm."""
    sid, day = _slot_service(db, capacity=1)
    start, end = _slot_window(sid, day)
    a = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(day, 8),
    )
    b = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_B,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(day, 8),
    )
    assert a.status == b.status == "requested"


def test_o6_b3_capacity_three_allows_three_confirms(db: PgConn) -> None:
    """O6-B3: capacity 3 permits three confirmed bookings on the same window."""
    sid, day = _slot_service(db, capacity=3)
    start, end = _slot_window(sid, day)
    owner = _vendor_owner(db)
    for cust in (CUSTOMER_A, CUSTOMER_B, CUSTOMER_A):
        req = create_booking_request(
            service_id=sid,
            customer_id=cust,
            idempotency_key=uuid.uuid4().hex,
            slot_start=start,
            slot_end=end,
            now=_freeze(day, 8),
        )
        transition_booking_request(booking_id=req.id, to="confirmed", actor_id=owner)


def test_o6_b4_capacity_three_fourth_confirm_rejected(db: PgConn) -> None:
    """O6-B4: fourth confirm on a capacity-3 slot is rejected."""
    _ensure_extra_customers(db)
    sid, day = _slot_service(db, capacity=3)
    start, end = _slot_window(sid, day)
    owner = _vendor_owner(db)
    pending: list[str] = []
    for cust in (CUSTOMER_A, CUSTOMER_B, CUSTOMER_C, CUSTOMER_D):
        req = create_booking_request(
            service_id=sid,
            customer_id=cust,
            idempotency_key=uuid.uuid4().hex,
            slot_start=start,
            slot_end=end,
            now=_freeze(day, 8),
        )
        pending.append(req.id)
    for bid in pending[:3]:
        transition_booking_request(booking_id=bid, to="confirmed", actor_id=owner)
    with pytest.raises(AppError) as exc:
        transition_booking_request(booking_id=pending[3], to="confirmed", actor_id=owner)
    assert exc.value.details.get("message_key") == "services.slotBooking.errors.capacityExceeded"


def test_o6_b5_declined_slot_becomes_available_again(db: PgConn) -> None:
    """O6-B5: declining a request returns the slot to the available list."""
    sid, day = _slot_service(db, capacity=1)
    start, end = _slot_window(sid, day)
    req = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(day, 8),
    )
    transition_booking_request(
        booking_id=req.id, to="declined", actor_id=_vendor_owner(db)
    )
    slots = list_available_slots(
        service_id=sid,
        package_id=None,
        from_date=day,
        to_date=day,
        now=_freeze(day, 8),
    )
    assert any(s == start and e == end for s, e in slots)


def test_o6_b6_confirm_rejected_when_request_expired(db: PgConn) -> None:
    """O6-B6: vendor cannot confirm after the request expiry (incl. capped at slot start)."""
    sid, day = _slot_service(db)
    start, end = _slot_window(sid, day)
    req = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(day, 8),
    )
    db.run(
        f"UPDATE public.service_booking_requests SET expires_at = timezone('utc', now()) - interval '1 minute' "
        f"WHERE id = '{req.id}'"
    )
    with pytest.raises(AppError) as exc:
        transition_booking_request(
            booking_id=req.id, to="confirmed", actor_id=_vendor_owner(db)
        )
    assert exc.value.details.get("message_key") == "services.slotBooking.errors.invalidTransition"


def test_o6_b7_other_vendor_cannot_confirm(db: PgConn) -> None:
    """O6-B7: vendor who does not own the service cannot confirm."""
    sid, day = _slot_service(db)
    start, end = _slot_window(sid, day)
    req = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(day, 8),
    )
    with pytest.raises(AppError) as exc:
        transition_booking_request(
            booking_id=req.id, to="confirmed", actor_id=VENDOR_A_OWNER
        )
    assert exc.value.http_status == 403


def test_o6_b8_other_customer_cannot_cancel(db: PgConn) -> None:
    """O6-B8: only the booking customer may cancel."""
    sid, day = _slot_service(db)
    start, end = _slot_window(sid, day)
    req = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(day, 8),
    )
    with pytest.raises(AppError) as exc:
        transition_booking_request(
            booking_id=req.id, to="cancelled", actor_id=CUSTOMER_B
        )
    assert exc.value.http_status == 403


def test_o6_b9_customer_cannot_decline(db: PgConn) -> None:
    """O6-B9: customers cannot decline (vendor-only)."""
    sid, day = _slot_service(db)
    start, end = _slot_window(sid, day)
    req = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(day, 8),
    )
    with pytest.raises(AppError) as exc:
        transition_booking_request(
            booking_id=req.id, to="declined", actor_id=CUSTOMER_A
        )
    assert exc.value.http_status == 403


def test_o6_b10_closed_date_excluded_at_db_layer(db: PgConn) -> None:
    """O6-B10: closed dates suppress slots via the store layer (not only pure math)."""
    sid, day = _slot_service(db)
    db.run(
        f"INSERT INTO public.service_booking_closed_dates (service_id, closed_date) "
        f"VALUES ('{sid}', '{day.isoformat()}'::date) ON CONFLICT DO NOTHING"
    )
    slots = list_available_slots(
        service_id=sid,
        package_id=None,
        from_date=day,
        to_date=day,
        now=_freeze(day, 8),
    )
    assert slots == []


def test_expire_stale_sweep_continues_on_row_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.services.booking.store as booking_store

    class _Result:
        ok = True
        rows = ["id-a", "id-b"]

    monkeypatch.setattr(booking_store, "run_sql_script", lambda _script: _Result())
    calls: list[str] = []

    def _expire(*, booking_id: str) -> object:
        calls.append(booking_id)
        if booking_id == "id-a":
            raise RuntimeError("boom")
        return object()

    monkeypatch.setattr(booking_store, "expire_booking_request", _expire)
    assert booking_store.expire_stale_booking_requests() == 1
    assert calls == ["id-a", "id-b"]


def test_repeat_confirm_is_idempotent_for_vendor(db: PgConn) -> None:
    sid, day = _slot_service(db)
    start, end = _slot_window(sid, day)
    req = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(day, 8),
    )
    owner = _vendor_owner(db)
    first = transition_booking_request(booking_id=req.id, to="confirmed", actor_id=owner)
    again = transition_booking_request(booking_id=req.id, to="confirmed", actor_id=owner)
    assert first.status == again.status == "confirmed"


def test_expired_request(db: PgConn) -> None:
    sid, day = _slot_service(db)
    start, end = _slot_window(sid, day)
    req = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(day, 8),
    )
    db.run(
        f"UPDATE public.service_booking_requests SET expires_at = timezone('utc', now()) - interval '1 minute' "
        f"WHERE id = '{req.id}'"
    )
    expired = expire_booking_request(booking_id=req.id)
    assert expired.status == "expired"


def test_past_slot_rejected_on_create(db: PgConn) -> None:
    sid, day = _slot_service(db)
    start, end = _slot_window(sid, day)
    with pytest.raises(AppError) as exc:
        create_booking_request(
            service_id=sid,
            customer_id=CUSTOMER_A,
            idempotency_key=uuid.uuid4().hex,
            slot_start=start,
            slot_end=end,
            now=_freeze(day, 15),
        )
    assert exc.value.details.get("message_key") == "services.slotBooking.errors.pastSlot"


def test_expire_tick_requires_internal_token() -> None:
    app = create_app()
    tc = TestClient(app)
    res = tc.post("/internal/service-bookings/expire-tick", json={"limit": 5})
    assert res.status_code == 401


def test_api_flag_off_returns_404() -> None:
    app = create_app()
    client = MagicMock()
    client.client.table.return_value.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = MagicMock(
        data=None
    )

    def _client() -> MagicMock:
        return MagicMock(client=client)

    app.dependency_overrides[get_supabase_client] = _client
    tc = TestClient(app)
    res = tc.get(f"/services/{uuid.uuid4()}/booking-slots")
    assert res.status_code == 404
    assert res.json()["error"]["details"]["message_key"] == "services.slotBooking.errors.disabled"
    app.dependency_overrides.clear()