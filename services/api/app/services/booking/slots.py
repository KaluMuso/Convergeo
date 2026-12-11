"""Pure slot generation for appointment booking."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

SlotStatus = Literal["requested", "confirmed", "declined", "cancelled", "expired"]
ACTIVE_STATUSES: frozenset[str] = frozenset({"requested", "confirmed"})


@dataclass(frozen=True, slots=True)
class DayHours:
    day: int
    open: str
    close: str


@dataclass(frozen=True, slots=True)
class SlotOccupancy:
    slot_start: datetime
    slot_end: datetime
    status: str


@dataclass(frozen=True, slots=True)
class SlotBookingConfig:
    slot_step_min: int
    buffer_min: int
    lead_time_min: int
    horizon_days: int
    capacity_per_slot: int


def _parse_hhmm(value: str) -> time:
    hour, minute = value.split(":", 1)
    return time(int(hour), int(minute))


def _local_day_bounds(
    day: date,
    hours_row: DayHours,
    tz: ZoneInfo,
) -> tuple[datetime, datetime] | None:
    open_t = _parse_hhmm(hours_row.open)
    close_t = _parse_hhmm(hours_row.close)
    start = datetime.combine(day, open_t, tzinfo=tz)
    end = datetime.combine(day, close_t, tzinfo=tz)
    if end <= start:
        return None
    return start, end


def _occupancies_at_slot(
    occupancies: list[SlotOccupancy],
    slot_start: datetime,
    slot_end: datetime,
) -> int:
    n = 0
    for row in occupancies:
        if row.status not in ACTIVE_STATUSES:
            continue
        if row.slot_start == slot_start and row.slot_end == slot_end:
            n += 1
    return n


def _buffer_blocks(
    occupancies: list[SlotOccupancy],
    *,
    candidate_start: datetime,
    candidate_end: datetime,
    buffer: timedelta,
) -> bool:
    if buffer <= timedelta(0):
        return False
    for row in occupancies:
        if row.status not in ACTIVE_STATUSES:
            continue
        blocked_start = row.slot_start - buffer
        blocked_end = row.slot_end + buffer
        if candidate_start < blocked_end and candidate_end > blocked_start:
            return True
    return False


def available_slots(
    *,
    now: datetime,
    tz: ZoneInfo,
    hours: list[DayHours],
    closed_dates: set[date],
    duration_min: int,
    config: SlotBookingConfig,
    occupancies: list[SlotOccupancy],
    range_start: date | None = None,
    range_end: date | None = None,
) -> list[tuple[datetime, datetime]]:
    """Return UTC-aware slot (start, end) pairs that can still be requested."""
    if duration_min <= 0 or config.capacity_per_slot < 1:
        return []
    if not hours:
        return []

    local_now = now.astimezone(tz)
    earliest = local_now + timedelta(minutes=config.lead_time_min)
    horizon_end = local_now.date() + timedelta(days=config.horizon_days)
    start_day = max(local_now.date(), range_start or local_now.date())
    end_day = min(horizon_end, range_end or horizon_end)
    if start_day > end_day:
        return []

    step = timedelta(minutes=config.slot_step_min)
    duration = timedelta(minutes=duration_min)
    buffer = timedelta(minutes=config.buffer_min)

    hours_by_day: dict[int, DayHours] = {}
    for row in hours:
        if 0 <= row.day <= 6:
            hours_by_day[row.day] = row

    slots: list[tuple[datetime, datetime]] = []
    day = start_day
    while day <= end_day:
        if day in closed_dates:
            day += timedelta(days=1)
            continue
        day_hours = hours_by_day.get(day.weekday())
        if day_hours is None:
            day += timedelta(days=1)
            continue
        bounds = _local_day_bounds(day, day_hours, tz)
        if bounds is None:
            day += timedelta(days=1)
            continue
        window_start, window_end = bounds
        cursor = window_start
        while cursor + duration <= window_end:
            candidate_end = cursor + duration
            if cursor >= earliest:
                if not _buffer_blocks(
                    occupancies,
                    candidate_start=cursor,
                    candidate_end=candidate_end,
                    buffer=buffer,
                ):
                    used = _occupancies_at_slot(occupancies, cursor, candidate_end)
                    if used < config.capacity_per_slot:
                        slots.append((cursor, candidate_end))
            cursor += step
        day += timedelta(days=1)
    return slots


def slot_is_bookable(
    *,
    slot_start: datetime,
    slot_end: datetime,
    now: datetime,
    tz: ZoneInfo,
    hours: list[DayHours],
    closed_dates: set[date],
    duration_min: int,
    config: SlotBookingConfig,
    occupancies: list[SlotOccupancy],
) -> bool:
    """True when ``slot_start``/``slot_end`` is offered by ``available_slots``."""
    day = slot_start.astimezone(tz).date()
    candidates = available_slots(
        now=now,
        tz=tz,
        hours=hours,
        closed_dates=closed_dates,
        duration_min=duration_min,
        config=config,
        occupancies=occupancies,
        range_start=day,
        range_end=day,
    )
    return any(s == slot_start and e == slot_end for s, e in candidates)