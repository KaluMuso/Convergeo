"""Persistence for appointment slot booking."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from app.errors import AppError
from app.schemas.service_archetypes import DayHours as SchemaDayHours
from app.schemas.service_archetypes import effective_archetype, tolerant_service_attributes
from app.services.booking.slots import (
    ACTIVE_STATUSES,
    DayHours,
    SlotBookingConfig,
    SlotOccupancy,
    available_slots,
    slot_is_bookable,
)
from app.services.orders.audit import run_sql_script, sql_literal
from app.services.stock.claim import sql_uuid

BookingRequestStatus = Literal["requested", "confirmed", "declined", "cancelled", "expired"]


@dataclass(frozen=True, slots=True)
class BookingRequest:
    id: str
    service_id: str
    vendor_id: str
    customer_id: str
    package_id: str | None
    slot_start: datetime
    slot_end: datetime
    duration_min: int
    staff_preference: str | None
    note: str | None
    status: BookingRequestStatus
    expires_at: datetime
    created_at: str
    replayed: bool = False


def _row_sql(where: str, *, limit: int = 1) -> str:
    return f"""
select json_build_object(
  'id', id,
  'service_id', service_id,
  'vendor_id', vendor_id,
  'customer_id', customer_id,
  'package_id', package_id,
  'slot_start', slot_start,
  'slot_end', slot_end,
  'duration_min', duration_min,
  'staff_preference', staff_preference,
  'note', note,
  'status', status,
  'expires_at', expires_at,
  'created_at', created_at
)::text
from public.service_booking_requests
where {where}
order by created_at desc
limit {int(limit)};
"""


def _parse(raw: str, *, replayed: bool = False) -> BookingRequest:
    d: dict[str, Any] = json.loads(raw)
    return BookingRequest(
        id=str(d["id"]),
        service_id=str(d["service_id"]),
        vendor_id=str(d["vendor_id"]),
        customer_id=str(d["customer_id"]),
        package_id=str(d["package_id"]) if d.get("package_id") else None,
        slot_start=datetime.fromisoformat(str(d["slot_start"]).replace("Z", "+00:00")),
        slot_end=datetime.fromisoformat(str(d["slot_end"]).replace("Z", "+00:00")),
        duration_min=int(d["duration_min"]),
        staff_preference=d.get("staff_preference"),
        note=d.get("note"),
        status=d["status"],
        expires_at=datetime.fromisoformat(str(d["expires_at"]).replace("Z", "+00:00")),
        created_at=str(d["created_at"]),
        replayed=replayed,
    )


def _service_not_found() -> AppError:
    return AppError(
        code="not_found",
        message="Service not found",
        http_status=404,
        details={"message_key": "services.errors.not_found"},
    )


def _load_context(service_id: str) -> dict[str, Any]:
    sid = sql_uuid(service_id, "service_id")
    row = run_sql_script(
        f"""
select json_build_object(
  'vendor_id', s.vendor_id::text,
  'status', s.status,
  'category', s.category,
  'archetype', s.archetype,
  'attributes', s.attributes,
  'owner_user_id', v.owner_user_id::text,
  'cfg', (
    select json_build_object(
      'enabled', c.enabled,
      'timezone', c.timezone,
      'slot_step_min', c.slot_step_min,
      'buffer_min', c.buffer_min,
      'lead_time_min', c.lead_time_min,
      'horizon_days', c.horizon_days,
      'capacity_per_slot', c.capacity_per_slot,
      'request_ttl_min', c.request_ttl_min
    )
    from public.service_booking_configs c
    where c.service_id = s.id
  )
)::text
from public.services s
join public.vendors v on v.id = s.vendor_id
where s.id = {sid};
"""
    )
    if not row.ok:
        raise RuntimeError(row.error or "service lookup failed")
    if not row.rows:
        raise _service_not_found()
    return json.loads(row.rows[0])


def _slot_hours(service_row: dict[str, Any]) -> list[DayHours]:
    parsed = _hours_from_attrs(service_row)
    return [DayHours(day=h.day, open=h.open, close=h.close) for h in parsed]


def _hours_from_attrs(service_row: dict[str, Any]) -> list[SchemaDayHours]:
    archetype = effective_archetype(service_row)
    attrs = tolerant_service_attributes(archetype, service_row.get("attributes"))
    raw_hours = attrs.get("hours") or []
    out: list[SchemaDayHours] = []
    for item in raw_hours:
        if isinstance(item, dict):
            try:
                out.append(SchemaDayHours.model_validate(item))
            except Exception:
                continue
    return out


def _closed_dates(service_id: str) -> set[date]:
    sid = sql_uuid(service_id, "service_id")
    rows = run_sql_script(
        f"select closed_on::text from public.service_booking_closed_dates where service_id = {sid};"
    )
    if not rows.ok:
        return set()
    result: set[date] = set()
    for line in rows.rows:
        result.add(date.fromisoformat(line))
    return result


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _occupancies(service_id: str, *, now: datetime | None = None) -> list[SlotOccupancy]:
    sid = sql_uuid(service_id, "service_id")
    statuses = ", ".join(sql_literal(s) for s in sorted(ACTIVE_STATUSES))
    moment = now or datetime.now(UTC)
    moment_sql = sql_literal(moment.isoformat())
    rows = run_sql_script(
        f"""
select concat_ws('|', slot_start::text, slot_end::text, status, expires_at::text)
from public.service_booking_requests
where service_id = {sid}
  and status in ({statuses})
  and (status <> 'requested' or expires_at > {moment_sql}::timestamptz);
"""
    )
    if not rows.ok:
        return []
    out: list[SlotOccupancy] = []
    for line in rows.rows:
        start_s, end_s, status, exp_s = line.split("|", 3)
        out.append(
            SlotOccupancy(
                slot_start=datetime.fromisoformat(start_s.replace("Z", "+00:00")),
                slot_end=datetime.fromisoformat(end_s.replace("Z", "+00:00")),
                status=status,
                expires_at=datetime.fromisoformat(exp_s.replace("Z", "+00:00")),
            )
        )
    return out


def _config_from_row(cfg: dict[str, Any] | None) -> SlotBookingConfig:
    if not cfg:
        return SlotBookingConfig(
            slot_step_min=15,
            buffer_min=0,
            lead_time_min=60,
            horizon_days=14,
            capacity_per_slot=1,
        )
    return SlotBookingConfig(
        slot_step_min=int(cfg["slot_step_min"]),
        buffer_min=int(cfg["buffer_min"]),
        lead_time_min=int(cfg["lead_time_min"]),
        horizon_days=int(cfg["horizon_days"]),
        capacity_per_slot=int(cfg["capacity_per_slot"]),
    )


def _duration_for_package(service_id: str, package_id: str | None) -> int:
    if not package_id:
        return 30
    pid = sql_uuid(package_id, "package_id")
    sid = sql_uuid(service_id, "service_id")
    row = run_sql_script(
        f"""
select coalesce((p.attributes->>'duration_min')::int, 30)
from public.service_packages p
where p.id = {pid} and p.service_id = {sid} and p.status = 'active';
"""
    )
    if not row.ok or not row.rows:
        raise AppError(
            code="not_found",
            message="Package not found",
            http_status=404,
            details={"message_key": "services.slotBooking.errors.packageNotFound"},
        )
    return int(row.rows[0])


def list_available_slots(
    *,
    service_id: str,
    package_id: str | None,
    from_date: date | None,
    to_date: date | None,
    now: datetime | None = None,
) -> list[tuple[datetime, datetime]]:
    ctx = _load_context(service_id)
    if ctx.get("status") != "active":
        raise _service_not_found()
    cfg_row = ctx.get("cfg")
    if not cfg_row or not cfg_row.get("enabled"):
        raise AppError(
            code="not_found",
            message="Slot booking not enabled",
            http_status=404,
            details={"message_key": "services.slotBooking.errors.notEnabled"},
        )
    config = _config_from_row(cfg_row)
    tz = ZoneInfo(str(cfg_row.get("timezone") or "Africa/Lusaka"))
    hours = _slot_hours(ctx)
    duration = _duration_for_package(service_id, package_id)
    moment = now or datetime.now(UTC)
    occupancies = _occupancies(service_id, now=moment)
    closed = _closed_dates(service_id)
    return available_slots(
        now=moment,
        tz=tz,
        hours=hours,
        closed_dates=closed,
        duration_min=duration,
        config=config,
        occupancies=occupancies,
        range_start=from_date,
        range_end=to_date,
    )


def create_booking_request(
    *,
    service_id: str,
    customer_id: str,
    idempotency_key: str,
    slot_start: datetime,
    slot_end: datetime,
    package_id: str | None = None,
    staff_preference: str | None = None,
    note: str | None = None,
    now: datetime | None = None,
) -> BookingRequest:
    sid = sql_uuid(service_id, "service_id")
    cust = sql_uuid(customer_id, "customer_id")
    key = sql_literal(idempotency_key)
    existing = run_sql_script(
        _row_sql(f"customer_id = {cust} and service_id = {sid} and idempotency_key = {key}")
    )
    if existing.ok and existing.rows:
        return _parse(existing.rows[0], replayed=True)

    ctx = _load_context(service_id)
    if ctx.get("status") != "active":
        raise _service_not_found()
    owner = ctx.get("owner_user_id") or ""
    if owner == customer_id:
        raise AppError(
            code="forbidden",
            message="You cannot book your own service",
            http_status=422,
            details={"message_key": "services.booking.errors.ownService"},
        )
    cfg_row = ctx.get("cfg")
    if not cfg_row or not cfg_row.get("enabled"):
        raise AppError(
            code="conflict",
            message="Slot booking is not enabled for this service",
            http_status=409,
            details={"message_key": "services.slotBooking.errors.notEnabled"},
        )
    config = _config_from_row(cfg_row)
    tz = ZoneInfo(str(cfg_row.get("timezone") or "Africa/Lusaka"))
    hours = _slot_hours(ctx)
    duration = _duration_for_package(service_id, package_id)
    if int((slot_end - slot_start).total_seconds() // 60) != duration:
        raise AppError(
            code="invalid_slot",
            message="Slot length does not match service duration",
            http_status=422,
            details={"message_key": "services.slotBooking.errors.slotDurationMismatch"},
        )
    slot_start = _as_utc(slot_start)
    slot_end = _as_utc(slot_end)
    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    else:
        moment = moment.astimezone(UTC)
    open_req = run_sql_script(
        f"""
select count(*)::text
from public.service_booking_requests
where service_id = {sid}
  and customer_id = {cust}
  and status in ('requested', 'confirmed')
  and (status <> 'requested' or expires_at > {sql_literal(moment.isoformat())}::timestamptz);
"""
    )
    if open_req.ok and open_req.rows and int(open_req.rows[0]) > 0:
        raise AppError(
            code="conflict",
            message="You already have an open booking request for this service",
            http_status=409,
            details={"message_key": "services.slotBooking.errors.alreadyRequested"},
        )
    occupancies = _occupancies(service_id, now=moment)
    if slot_start < moment:
        raise AppError(
            code="invalid_slot",
            message="Cannot book a slot in the past",
            http_status=422,
            details={"message_key": "services.slotBooking.errors.pastSlot"},
        )
    if not slot_is_bookable(
        slot_start=slot_start,
        slot_end=slot_end,
        now=moment,
        tz=tz,
        hours=hours,
        closed_dates=_closed_dates(service_id),
        duration_min=duration,
        config=config,
        occupancies=occupancies,
    ):
        raise AppError(
            code="invalid_slot",
            message="Slot is not available",
            http_status=409,
            details={"message_key": "services.slotBooking.errors.slotUnavailable"},
        )

    ttl_min = int(cfg_row.get("request_ttl_min") or 240)
    expires_at = min(moment + timedelta(minutes=ttl_min), slot_start)
    pkg_sql = sql_uuid(package_id, "package_id") if package_id else "null"
    staff_sql = sql_literal(staff_preference) if staff_preference else "null"
    note_sql = sql_literal(note) if note else "null"
    start_sql = sql_literal(slot_start.isoformat())
    end_sql = sql_literal(slot_end.isoformat())
    exp_sql = sql_literal(expires_at.isoformat())
    vendor_sql = sql_uuid(str(ctx["vendor_id"]), "vendor_id")

    insert = run_sql_script(
        f"""
insert into public.service_booking_requests (
  service_id, vendor_id, customer_id, package_id,
  slot_start, slot_end, duration_min, staff_preference, note,
  idempotency_key, expires_at
) values (
  {sid}, {vendor_sql}, {cust}, {pkg_sql},
  {start_sql}::timestamptz, {end_sql}::timestamptz, {duration},
  {staff_sql}, {note_sql},
  {key}, {exp_sql}::timestamptz
)
returning id::text;
"""
    )
    if not insert.ok:
        raise RuntimeError(insert.error or "insert failed")
    rid = insert.rows[0]
    loaded = run_sql_script(_row_sql(f"id = {sql_uuid(rid, 'id')}"))
    if not loaded.ok or not loaded.rows:
        raise RuntimeError("failed to load new booking request")
    return _parse(loaded.rows[0])


def transition_booking_request(
    *,
    booking_id: str,
    to: BookingRequestStatus,
    actor_id: str,
) -> BookingRequest:
    bid = sql_uuid(booking_id, "booking_id")
    actor = sql_uuid(actor_id, "actor_id")
    result = run_sql_script(
        f"select public.transition_service_booking_request({bid}, {sql_literal(to)}, {actor});"
    )
    if not result.ok:
        err = result.error or ""
        if "booking request not found" in err:
            raise AppError(
                code="not_found",
                message="Booking request not found",
                http_status=404,
                details={"message_key": "services.slotBooking.errors.notFound"},
            )
        if "capacity exceeded" in err.lower():
            raise AppError(
                code="conflict",
                message="Slot is fully booked",
                http_status=409,
                details={"message_key": "services.slotBooking.errors.capacityExceeded"},
            )
        if "invalid transition" in err or "expired" in err.lower():
            raise AppError(
                code="conflict",
                message="Invalid booking transition",
                http_status=409,
                details={"message_key": "services.slotBooking.errors.invalidTransition"},
            )
        if "only the" in err:
            raise AppError(
                code="forbidden",
                message="Not allowed",
                http_status=403,
                details={"message_key": "services.slotBooking.errors.forbidden"},
            )
        raise RuntimeError(err)
    loaded = run_sql_script(_row_sql(f"id = {bid}"))
    if not loaded.ok or not loaded.rows:
        raise RuntimeError("transition succeeded but row missing")
    return _parse(loaded.rows[0])


def expire_stale_booking_requests(*, limit: int = 50) -> int:
    lim = max(1, min(int(limit), 200))
    rows = run_sql_script(
        f"""
select id::text
from public.service_booking_requests
where status = 'requested'
  and expires_at <= timezone('utc', now())
order by expires_at asc
limit {lim};
"""
    )
    if not rows.ok:
        raise RuntimeError(rows.error or "expire list failed")
    expired = 0
    for rid in rows.rows:
        try:
            expire_booking_request(booking_id=rid)
            expired += 1
        except Exception:
            continue
    return expired


def expire_booking_request(*, booking_id: str) -> BookingRequest:
    bid = sql_uuid(booking_id, "booking_id")
    result = run_sql_script(
        f"""
select public.transition_service_booking_request(
  {bid}, 'expired', '00000000-0000-0000-0000-000000000000'::uuid
);
"""
    )
    if not result.ok:
        raise RuntimeError(result.error or "expire failed")
    loaded = run_sql_script(_row_sql(f"id = {bid}"))
    if not loaded.ok or not loaded.rows:
        raise RuntimeError("expire succeeded but row missing")
    return _parse(loaded.rows[0])