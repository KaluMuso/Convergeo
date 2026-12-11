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
    expires_at: datetime | None = None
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

def _local_day_bounds(day: date, hours_row: DayHours, tz: ZoneInfo):
    open_t = _parse_hhmm(hours_row.open)
    close_t = _parse_hhmm(hours_row.close)
    start = datetime.combine(day, open_t, tzinfo=tz)
    end = datetime.combine(day, close_t, tzinfo=tz)
    if end <= start:
        return None
    return start, end

def _is_active_occupancy(row: SlotOccupancy, *, now: datetime) -> bool:
    if row.status not in ACTIVE_STATUSES:
        return False
    if row.status == "requested" and row.expires_at is not None and row.expires_at <= now:
        return False
    return True

def _ranges_overlap(a_start, a_end, b_start, b_end) -> bool:
    return a_start < b_end and a_end > b_start

def _overlap_count(occupancies, *, candidate_start, candidate_end, buffer, now) -> int:
    n = 0
    for row in occupancies:
        if not _is_active_occupancy(row, now=now):
            continue
        blocked_start = row.slot_start - buffer
        blocked_end = row.slot_end + buffer
        if _ranges_overlap(candidate_start, candidate_end, blocked_start, blocked_end):
            n += 1
    return n

def available_slots(*, now, tz, hours, closed_dates, duration_min, config, occupancies, range_start=None, range_end=None):
    if duration_min <= 0 or config.capacity_per_slot < 1 or not hours:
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
    hours_by_day = {row.day: row for row in hours if 0 <= row.day <= 6}
    slots = []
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
                used = _overlap_count(occupancies, candidate_start=cursor, candidate_end=candidate_end, buffer=buffer, now=now)
                if used < config.capacity_per_slot:
                    slots.append((cursor, candidate_end))
            cursor += step
        day += timedelta(days=1)
    return slots

def slot_is_bookable(**kwargs) -> bool:
    slot_start = kwargs["slot_start"]
    slot_end = kwargs["slot_end"]
    day = slot_start.astimezone(kwargs["tz"]).date()
    candidates = available_slots(**{**kwargs, "range_start": day, "range_end": day})
    return any(s == slot_start and e == slot_end for s, e in candidates)
