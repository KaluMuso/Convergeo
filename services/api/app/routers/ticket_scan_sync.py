"""Organiser-scoped offline scan-sync payload (M10-P05).

Pre-event sync for the organiser scanner PWA: returns, per issued ticket, a
horizon of rotating-window signatures derived from the ticket's `qr_secret`.
The raw secret never leaves the server -- only the derived HMAC signatures do,
so the device can validate an offline scan `{ticket_id, window, sig}` against
the cached signatures (with the same +/-1 window tolerance the online verify
endpoint uses) without ever holding a credential that could forge a new code.

Reuses `current_window` / `window_sig` from `app.routers.ticket_verify` so the
signature derivation is byte-for-byte identical to the online verify path.
Does NOT edit or reimplement `ticket_verify.py` -- the offline queue is
reconciled by POSTing to the existing `/tickets/verify/batch` endpoint.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.ticket_verify import current_window, is_uuid, window_sig
from app.schemas.base import StrictModel
from app.services.db_chunk import fetch_all_rows
from app.services.events.teams import SCAN_ROLES, TeamRole, require_event_role
from app.services.kyc.state_machine import ServiceRoleClient
from fastapi import APIRouter, Depends
from pydantic import Field

router = APIRouter(prefix="/events", tags=["ticket-scan-sync"])

# Rotating window is 60s (matches ticket_verify.current_window). The horizon
# runs from doors-open lead time to the end of the date (plus a grace period),
# or 8 hours after the start when no end time is set. Each synced ticket costs
# about 1 KB an hour of horizon, so one sync never covers more than 12 hours and
# never sends minutes that have already passed; longer dates need another sync.
_WINDOW_SECONDS = 60
_HORIZON_BEFORE = timedelta(hours=2)
_HORIZON_AFTER = timedelta(hours=8)
_HORIZON_AFTER_END = timedelta(hours=1)
_HORIZON_MAX = timedelta(hours=12)
_HORIZON_PAST_GRACE = timedelta(minutes=5)
# A synced list can check tickets without the server, so door staff only get it
# close to the date. The organiser and managers can prepare earlier.
_DOOR_SYNC_LEAD = timedelta(hours=12)
# Exactly what the verify endpoint will check in: anything else would show green
# at an offline gate and be refused later.
_SCANNABLE_STATUS = "issued"


class ScanSyncTicket(StrictModel):
    ticket_id: str
    holder_name: str | None = None
    ticket_type_name: str
    id_check_required: bool = False
    # Positional: window_sigs[i] corresponds to window (horizon_start_window + i).
    # Keeps the payload compact -- no need to repeat the window number per sig.
    window_sigs: list[str]
    pin_hash_present: bool


class ScanSyncResponse(StrictModel):
    event_id: str
    instance_id: str
    starts_at: datetime
    event_title: str = ""
    window_seconds: int = Field(default=_WINDOW_SECONDS)
    horizon_start_window: int
    horizon_end_window: int
    tickets: list[ScanSyncTicket] = Field(default_factory=list)


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return None


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)]


def _parse_starts_at(value: Any) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=UTC)
        return parsed
    raise ValueError(f"Unsupported datetime value: {value!r}")


def _load_event_for_scanner(
    client: Any,
    *,
    event_id: str,
    user_id: str,
) -> tuple[dict[str, Any], TeamRole]:
    """Load the event and the caller's role on it (same access as verify)."""
    row = (
        _single_row(
            client.table("events")
            .select("id, organiser_vendor_id, status, id_check_enabled, title")
            .eq("id", event_id)
            .maybe_single()
            .execute()
        )
        if is_uuid(event_id)
        else None
    )
    if row is None:
        raise AppError(
            code="not_found",
            message="Event not found",
            http_status=404,
            details={"message_key": "vendor.events.errors.not_found"},
        )
    vendor = _single_row(
        client.table("vendors")
        .select("id, owner_user_id")
        .eq("id", str(row["organiser_vendor_id"]))
        .maybe_single()
        .execute()
    )
    role = require_event_role(
        client,
        event_id=event_id,
        user_id=user_id,
        organiser_owner_user_id=str(vendor["owner_user_id"]) if vendor else None,
        allowed=SCAN_ROLES,
    )
    # Unpublished (draft) events keep their sold tickets valid, so gate staff must
    # still be able to download scan data; cancelled/completed events cannot.
    if row.get("status") not in {"published", "draft"}:
        raise AppError(
            code="tickets.event_not_published",
            message="Scan data is only available for live events",
            http_status=409,
            details={"message_key": "vendor.scan.errors.event_not_published"},
        )
    return row, role


def _instance_not_found() -> AppError:
    return AppError(
        code="not_found",
        message="Event instance not found",
        http_status=404,
        details={"message_key": "vendor.scan.errors.instance_not_found"},
    )


def _load_instance_for_event(
    client: Any,
    *,
    instance_id: str,
    event_id: str,
) -> dict[str, Any]:
    if not is_uuid(instance_id):
        raise _instance_not_found()
    response = (
        client.table("event_instances")
        .select("id, event_id, starts_at, ends_at")
        .eq("id", instance_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None or str(row.get("event_id")) != event_id:
        raise _instance_not_found()
    return row


def _load_issued_tickets(client: Any, instance_id: str) -> list[dict[str, Any]]:
    rows = fetch_all_rows(
        lambda: (
            client.table("tickets")
            .select(
                "id, status, order_item_id, qr_secret, pin_hash, holder_name, "
                "ticket_types(name, price_ngwee)"
            )
            .eq("instance_id", instance_id)
            .eq("status", _SCANNABLE_STATUS)
        )
    )
    return [row for row in rows if row.get("order_item_id")]


_ID_CHECK_THRESHOLD_NGWEE = 50_000


def _ticket_types_rel(row: dict[str, Any]) -> dict[str, Any] | None:
    related = row.get("ticket_types")
    if isinstance(related, dict):
        return related
    if isinstance(related, list) and related and isinstance(related[0], dict):
        return related[0]
    return None


def _ticket_type_name(row: dict[str, Any]) -> str:
    related = _ticket_types_rel(row)
    if related is not None:
        return str(related.get("name") or "")
    return str(row.get("ticket_type_name") or "")


def _id_check_required(row: dict[str, Any], *, event_enabled: bool) -> bool:
    if not event_enabled:
        return False
    related = _ticket_types_rel(row)
    price = related.get("price_ngwee") if related else row.get("ticket_price_ngwee")
    try:
        return int(price or 0) >= _ID_CHECK_THRESHOLD_NGWEE
    except (TypeError, ValueError):
        return False


def compute_horizon_windows(
    starts_at: datetime,
    ends_at: datetime | None = None,
    *,
    now: datetime | None = None,
) -> tuple[int, int]:
    """Bounded window range [start, end] (inclusive) worth caching right now."""
    synced_at = now or datetime.now(UTC)
    opens_at = starts_at - _HORIZON_BEFORE
    closes_at = starts_at + _HORIZON_AFTER
    if ends_at is not None:
        closes_at = max(closes_at, ends_at + _HORIZON_AFTER_END)
    # During the event, skip the minutes that are already gone. Once it is over
    # there is nothing left to skip to, so keep the original start.
    from_at = opens_at
    if opens_at < synced_at - _HORIZON_PAST_GRACE < closes_at:
        from_at = synced_at - _HORIZON_PAST_GRACE
    to_at = min(closes_at, from_at + _HORIZON_MAX)
    return current_window(from_at), current_window(to_at)


def build_scan_sync_response(
    *,
    event_id: str,
    instance: dict[str, Any],
    tickets: list[dict[str, Any]],
    event_title: str = "",
    id_check_enabled: bool = False,
) -> ScanSyncResponse:
    starts_at = _parse_starts_at(instance["starts_at"])
    ends_at = _parse_starts_at(instance["ends_at"]) if instance.get("ends_at") else None
    horizon_start, horizon_end = compute_horizon_windows(starts_at, ends_at)

    ticket_payloads: list[ScanSyncTicket] = []
    for row in tickets:
        secret = row.get("qr_secret")
        if not isinstance(secret, str) or not secret:
            # Secret not (yet) provisioned -- device falls back to online verify
            # for this ticket rather than caching an unusable entry.
            continue
        sigs = [window_sig(secret, w) for w in range(horizon_start, horizon_end + 1)]
        ticket_payloads.append(
            ScanSyncTicket(
                ticket_id=str(row["id"]),
                holder_name=(
                    str(row["holder_name"]) if row.get("holder_name") is not None else None
                ),
                ticket_type_name=_ticket_type_name(row),
                id_check_required=_id_check_required(row, event_enabled=id_check_enabled),
                window_sigs=sigs,
                pin_hash_present=bool(row.get("pin_hash")),
            )
        )

    return ScanSyncResponse(
        event_id=event_id,
        instance_id=str(instance["id"]),
        starts_at=starts_at,
        event_title=event_title,
        window_seconds=_WINDOW_SECONDS,
        horizon_start_window=horizon_start,
        horizon_end_window=horizon_end,
        tickets=ticket_payloads,
    )


class ScanInstance(StrictModel):
    id: str
    starts_at: datetime
    ends_at: datetime | None = None


class ScanContextResponse(StrictModel):
    event_id: str
    event_title: str
    instances: list[ScanInstance] = Field(default_factory=list)


@router.get("/{event_id}/scan-context", response_model=ScanContextResponse)
def get_scan_context(
    event_id: str,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> ScanContextResponse:
    """What the scanner needs to open: title and dates, for anyone allowed to scan."""
    client = service_client.client
    event, _ = _load_event_for_scanner(client, event_id=event_id, user_id=current_user.id)
    rows = _rows(
        client.table("event_instances")
        .select("id, starts_at, ends_at")
        .eq("event_id", event_id)
        .order("starts_at")
        .execute()
    )
    return ScanContextResponse(
        event_id=str(event["id"]),
        event_title=str(event.get("title") or ""),
        instances=[
            ScanInstance(
                id=str(row["id"]),
                starts_at=_parse_starts_at(row["starts_at"]),
                ends_at=_parse_starts_at(row["ends_at"]) if row.get("ends_at") else None,
            )
            for row in rows
        ],
    )


@router.get(
    "/{event_id}/instances/{instance_id}/scan-sync",
    response_model=ScanSyncResponse,
)
def get_scan_sync(
    event_id: str,
    instance_id: str,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> ScanSyncResponse:
    client = service_client.client

    event, role = _load_event_for_scanner(client, event_id=event_id, user_id=current_user.id)
    instance = _load_instance_for_event(client, instance_id=instance_id, event_id=event_id)
    starts_at = _parse_starts_at(instance["starts_at"])
    if role == "door" and datetime.now(UTC) < starts_at - _DOOR_SYNC_LEAD:
        raise AppError(
            code="scan_sync_too_early",
            message="Door staff can download the ticket list 12 hours before the start",
            http_status=409,
            details={"message_key": "vendor.scan.eventCheckIn.sync.tooEarly"},
        )
    tickets = _load_issued_tickets(client, instance_id)

    return build_scan_sync_response(
        event_id=event_id,
        instance=instance,
        tickets=tickets,
        event_title=str(event.get("title") or ""),
        id_check_enabled=bool(event.get("id_check_enabled")),
    )
