"""Appointment slot booking — pure slot math + DB transitions."""

# ruff: noqa: F811
from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

import pytest
from app.errors import AppError
from app.services.booking.flags import booking_slots_live, require_booking_slots_live
from app.services.booking.slots import DayHours, SlotBookingConfig, SlotOccupancy, available_slots
from app.services.booking.store import (
    create_booking_request,
    expire_booking_request,
    list_available_slots,
    transition_booking_request,
)
from fastapi.testclient import TestClient
from app.deps import get_supabase_client
from app.main import create_app
from tests.rls.conftest import PgConn
from tests.test_ticket_purchase import (  # noqa: F401
    CUSTOMER_A,
    CUSTOMER_B,
    SHOP_B,
    db,
)

TZ = ZoneInfo("Africa/Lusaka")
MONDAY = date(2026, 6, 1)
HOURS = [DayHours(day=0, open="09:00", close="17:00")]
BASE_CFG = SlotBookingConfig(
    slot_step_min=60,
    buffer_min=0,
    lead_time_min=0,
    horizon_days=7,
    capacity_per_slot=1,
)


def _freeze(monday: date, hour: int) -> datetime:
    return datetime.combine(monday, datetime.min.time(), tzinfo=TZ).replace(hour=hour)


def test_available_slots_closed_date_excluded() -> None:
    now = _freeze(MONDAY, 8)
    closed = {MONDAY}
    slots = available_slots(
        now=now,
        tz=TZ,
        hours=HOURS,
        closed_dates=closed,
        duration_min=60,
        config=BASE_CFG,
        occupancies=[],
    )
    assert slots == []


def test_available_slots_lead_time_and_horizon() -> None:
    now = _freeze(MONDAY, 10)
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
    now = _freeze(MONDAY, 8)
    cfg = SlotBookingConfig(
        slot_step_min=60,
        buffer_min=30,
        lead_time_min=0,
        horizon_days=1,
        capacity_per_slot=1,
    )
    occ = [
        SlotOccupancy(
            slot_start=_freeze(MONDAY, 10),
            slot_end=_freeze(MONDAY, 11),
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
    assert _freeze(MONDAY, 11) not in starts
    assert any(s.astimezone(TZ).hour >= 11 and s.astimezone(TZ).minute >= 30 for s in starts)


def test_duration_longer_than_open_window() -> None:
    now = _freeze(MONDAY, 8)
    short = [DayHours(day=0, open="09:00", close="09:45")]
    slots = available_slots(
        now=now,
        tz=TZ,
        hours=short,
        closed_dates=set(),
        duration_min=60,
        config=BASE_CFG,
        occupancies=[],
    )
    assert slots == []


def test_declined_occupancy_does_not_block_slot() -> None:
    now = _freeze(MONDAY, 8)
    occ = [
        SlotOccupancy(
            slot_start=_freeze(MONDAY, 10),
            slot_end=_freeze(MONDAY, 11),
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
    assert any(s == _freeze(MONDAY, 10) for s, _ in slots)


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


def _slot_service(
    db: PgConn,
    *,
    capacity: int = 1,
    buffer_min: int = 0,
    lead_time_min: int = 0,
) -> str:
    sid = str(uuid.uuid4())
    attrs = json.dumps({"hours": [{"day": 0, "open": "09:00", "close": "17:00"}]})
    db.run(
        "INSERT INTO public.services (id, vendor_id, category, title, status, attributes) "
        f"VALUES ('{sid}', '{SHOP_B}', 'beauty', 'Salon', 'active', '{attrs}'::jsonb)"
    )
    db.run(
        "INSERT INTO public.service_booking_configs "
        "(service_id, vendor_id, enabled, slot_step_min, buffer_min, lead_time_min, "
        "horizon_days, capacity_per_slot, request_ttl_min) "
        f"VALUES ('{sid}', '{SHOP_B}', true, 60, {buffer_min}, {lead_time_min}, 7, {capacity}, 60)"
    )
    return sid


def _slot_window(sid: str) -> tuple[datetime, datetime]:
    slots = list_available_slots(
        service_id=sid,
        package_id=None,
        from_date=MONDAY,
        to_date=MONDAY,
        now=_freeze(MONDAY, 8),
    )
    assert slots, "expected at least one slot"
    return slots[0]


def test_capacity_one_second_confirm_rejected(db: PgConn) -> None:
    sid = _slot_service(db, capacity=1)
    start, end = _slot_window(sid)
    key_a, key_b = uuid.uuid4().hex, uuid.uuid4().hex
    a = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=key_a,
        slot_start=start,
        slot_end=end,
        now=_freeze(MONDAY, 8),
    )
    b = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_B,
        idempotency_key=key_b,
        slot_start=start,
        slot_end=end,
        now=_freeze(MONDAY, 8),
    )
    owner = _vendor_owner(db)
    transition_booking_request(booking_id=a.id, to="confirmed", actor_id=owner)
    with pytest.raises(AppError) as exc:
        transition_booking_request(booking_id=b.id, to="confirmed", actor_id=owner)
    assert exc.value.details.get("message_key") == "services.slotBooking.errors.capacityExceeded"


def test_capacity_three_allows_three_confirms(db: PgConn) -> None:
    sid = _slot_service(db, capacity=3)
    start, end = _slot_window(sid)
    owner = _vendor_owner(db)
    ids = []
    for cust in (CUSTOMER_A, CUSTOMER_B, CUSTOMER_A):
        req = create_booking_request(
            service_id=sid,
            customer_id=cust,
            idempotency_key=uuid.uuid4().hex,
            slot_start=start,
            slot_end=end,
            now=_freeze(MONDAY, 8),
        )
        ids.append(req.id)
    for bid in ids:
        transition_booking_request(booking_id=bid, to="confirmed", actor_id=owner)


def test_repeat_confirm_is_idempotent(db: PgConn) -> None:
    sid = _slot_service(db)
    start, end = _slot_window(sid)
    req = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(MONDAY, 8),
    )
    owner = _vendor_owner(db)
    first = transition_booking_request(booking_id=req.id, to="confirmed", actor_id=owner)
    again = transition_booking_request(booking_id=req.id, to="confirmed", actor_id=owner)
    assert first.status == "confirmed" and again.status == "confirmed"


def test_declined_slot_becomes_available_again(db: PgConn) -> None:
    sid = _slot_service(db, capacity=1)
    start, end = _slot_window(sid)
    req = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(MONDAY, 8),
    )
    transition_booking_request(
        booking_id=req.id, to="declined", actor_id=_vendor_owner(db)
    )
    slots = list_available_slots(
        service_id=sid,
        package_id=None,
        from_date=start.date(),
        to_date=start.date(),
        now=_freeze(MONDAY, 8),
    )
    assert any(s == start and e == end for s, e in slots)


def test_expired_request(db: PgConn) -> None:
    sid = _slot_service(db)
    start, end = _slot_window(sid)
    req = create_booking_request(
        service_id=sid,
        customer_id=CUSTOMER_A,
        idempotency_key=uuid.uuid4().hex,
        slot_start=start,
        slot_end=end,
        now=_freeze(MONDAY, 8),
    )
    db.run(
        f"UPDATE public.service_booking_requests SET expires_at = timezone('utc', now()) - interval '1 minute' "
        f"WHERE id = '{req.id}'"
    )
    expired = expire_booking_request(booking_id=req.id)
    assert expired.status == "expired"


def test_past_slot_rejected_on_create(db: PgConn) -> None:
    sid = _slot_service(db)
    start, end = _slot_window(sid)
    with pytest.raises(AppError) as exc:
        create_booking_request(
            service_id=sid,
            customer_id=CUSTOMER_A,
            idempotency_key=uuid.uuid4().hex,
            slot_start=start,
            slot_end=end,
            now=_freeze(MONDAY, 15),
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