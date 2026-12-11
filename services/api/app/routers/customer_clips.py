"""M17 customer clips — shopper upload, feed, report (flag ``clips_customer``)."""

from __future__ import annotations

import base64
import binascii
import json
import time
from datetime import UTC, datetime
from typing import Annotated, Any, Final, Protocol

from app.core.auth import CurrentUser, get_current_user
from app.core.ratelimit_policies import enforce_registered_policy
from app.deps import get_supabase_client
from app.errors import AppError
from app.media.cloudinary_signing import (
    MAX_CUSTOMER_CLIP_BYTES,
    MAX_CUSTOMER_CLIP_DURATION_S,
    build_signed_customer_clip_params,
)
from app.schemas.base import StrictModel
from app.services.clips import (
    customer_eligibility,
    customer_quota,
    customer_screen,
    customer_spend,
    customer_state_machine,
    flags,
)
from app.settings import Settings, get_settings
from fastapi import APIRouter, Depends, Query
from pydantic import Field

router = APIRouter(
    prefix="/customer-clips",
    tags=["customer-clips"],
    dependencies=[Depends(enforce_registered_policy)],
)

CLIPS_TABLE: Final = "customer_clips"
CONSENTS_TABLE: Final = "customer_clip_consents"
REPORTS_TABLE: Final = "customer_clip_reports"
MAX_PAGE_SIZE: Final = 20


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        return [data]
    return []


class EligibilityResponse(StrictModel):
    eligible: bool
    blockers: list[str]
    guidelines_version: str
    weekly_cap: int
    remaining_this_week: int


class ConsentRequest(StrictModel):
    adult_confirmed: bool
    guidelines_accepted: bool


class ConsentResponse(StrictModel):
    guidelines_version: str
    accepted_at: str | None


class ClipCreateRequest(StrictModel):
    caption: str | None = Field(default=None, max_length=customer_eligibility.CAPTION_MAX_LEN)
    file_size_bytes: int | None = Field(default=None, ge=1)
    duration_s: int | None = Field(default=None, ge=1)


class ClipCreateResponse(StrictModel):
    clip_id: str
    status: str
    cloud_name: str
    api_key: str
    timestamp: int
    signature: str
    folder: str
    allowed_formats: str
    max_file_size: int
    eager: str
    eager_async: str
    duration: int
    public_id: str | None = None
    notification_url: str | None = None
    eager_notification_url: str | None = None


class RenditionOut(StrictModel):
    url: str
    width: int
    bytes: int | None = None


class CustomerClipOut(StrictModel):
    id: str
    status: str
    caption: str | None
    poster_url: str | None
    duration_s: int | None
    renditions: dict[str, RenditionOut]
    view_count: int
    rejection_reason: str | None
    published_at: str | None
    created_at: str | None


class CustomerClipListResponse(StrictModel):
    items: list[CustomerClipOut]
    next_cursor: str | None = None


class ReportRequest(StrictModel):
    reason: str = Field(min_length=1, max_length=500)


class ReportResponse(StrictModel):
    clip_id: str
    reported: bool


def _remaining_weekly(service_client: ServiceRoleClient, user_id: str) -> tuple[int, int]:
    since = (datetime.now(UTC) - customer_quota.WINDOW).isoformat()
    used = 0
    for row in _rows(
        service_client.client.table(CLIPS_TABLE)
        .select("status, created_at")
        .eq("owner_user_id", user_id)
        .gte("created_at", since)
        .execute()
    ):
        if str(row.get("status") or "") in customer_quota.COUNT_STATUSES:
            used += 1
    cap = customer_quota.WEEKLY_CAP
    return cap, max(0, cap - used)


def _clip_out(row: dict[str, Any]) -> CustomerClipOut:
    renditions_raw = row.get("renditions") if isinstance(row.get("renditions"), dict) else {}
    renditions: dict[str, RenditionOut] = {}
    for key, value in renditions_raw.items():
        if isinstance(value, dict) and value.get("url"):
            renditions[key] = RenditionOut(
                url=str(value["url"]),
                width=int(value.get("width") or 480),
                bytes=value.get("bytes") if isinstance(value.get("bytes"), int) else None,
            )
    return CustomerClipOut(
        id=str(row["id"]),
        status=str(row.get("status") or ""),
        caption=row.get("caption"),
        poster_url=row.get("poster_url"),
        duration_s=row.get("duration_s"),
        renditions=renditions,
        view_count=int(row.get("view_count") or 0),
        rejection_reason=row.get("rejection_reason"),
        published_at=str(row["published_at"]) if row.get("published_at") else None,
        created_at=str(row["created_at"]) if row.get("created_at") else None,
    )


def _encode_cursor(published_at: str, clip_id: str) -> str:
    payload = json.dumps({"p": published_at, "i": clip_id}, separators=(",", ":"))
    return base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")


def _decode_cursor(cursor: str) -> tuple[str, str]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(padded.encode())
        data = json.loads(raw)
        return str(data["p"]), str(data["i"])
    except (KeyError, ValueError, binascii.Error, json.JSONDecodeError) as exc:
        raise AppError(
            code="invalid_cursor",
            message="Invalid feed cursor",
            http_status=400,
        ) from exc


def _own_clip(
    service_client: ServiceRoleClient, *, clip_id: str, owner_user_id: str
) -> dict[str, Any]:
    rows = _rows(
        service_client.client.table(CLIPS_TABLE)
        .select("*")
        .eq("id", clip_id)
        .maybe_single()
        .execute()
    )
    if not rows or str(rows[0].get("owner_user_id")) != owner_user_id:
        raise AppError(code="not_found", message="Not found", http_status=404)
    return rows[0]


@router.get("/eligibility", response_model=EligibilityResponse)
def get_eligibility(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> EligibilityResponse:
    flags.require_customer_clips_enabled(service_client)
    blockers = customer_eligibility.eligibility_blockers(service_client, user_id=current_user.id)
    cap, remaining = _remaining_weekly(service_client, current_user.id)
    return EligibilityResponse(
        eligible=not blockers,
        blockers=blockers,
        guidelines_version=customer_eligibility.CURRENT_GUIDELINES_VERSION,
        weekly_cap=cap,
        remaining_this_week=remaining,
    )


@router.post("/consent", response_model=ConsentResponse)
def record_consent(
    body: ConsentRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> ConsentResponse:
    flags.require_customer_clips_enabled(service_client)
    if not body.adult_confirmed or not body.guidelines_accepted:
        raise AppError(
            code="consent_required",
            message="Adult confirmation and guidelines acceptance are required",
            http_status=422,
            details={"i18n_key": "customerClips.consent.required"},
        )
    now = datetime.now(UTC).isoformat()
    row = {
        "user_id": current_user.id,
        "adult_confirmed_at": now,
        "accepted_at": now,
        "guidelines_version": customer_eligibility.CURRENT_GUIDELINES_VERSION,
    }
    _rows(
        service_client.client.table(CONSENTS_TABLE)
        .upsert(row, on_conflict="user_id")
        .execute()
    )
    return ConsentResponse(
        guidelines_version=customer_eligibility.CURRENT_GUIDELINES_VERSION,
        accepted_at=now,
    )


@router.post("", response_model=ClipCreateResponse)
def create_customer_clip(
    body: ClipCreateRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ClipCreateResponse:
    flags.require_customer_clips_enabled(service_client)
    customer_eligibility.assert_eligible(service_client, user_id=current_user.id)
    customer_spend.raise_if_killed(service_client)
    customer_quota.enforce_weekly_cap(service_client, user_id=current_user.id)

    if body.file_size_bytes is not None and body.file_size_bytes > MAX_CUSTOMER_CLIP_BYTES:
        raise AppError(
            code="file_too_large",
            message="Clip exceeds the maximum upload size",
            http_status=400,
            details={"max_bytes": MAX_CUSTOMER_CLIP_BYTES},
        )
    if body.duration_s is not None and body.duration_s > MAX_CUSTOMER_CLIP_DURATION_S:
        raise AppError(
            code="clip_too_long",
            message="Clip exceeds the maximum duration",
            http_status=400,
            details={"max_duration_s": MAX_CUSTOMER_CLIP_DURATION_S},
        )

    verdict = customer_screen.screen_text(body.caption)
    if not verdict.allowed:
        raise AppError(
            code="prohibited_clip",
            message="Clip caption is not permitted",
            http_status=422,
            details={"reason": verdict.reason, "matched": verdict.matched},
        )

    try:
        cloud_name = settings.cloudinary_cloud_name
        api_key = settings.cloudinary_api_key
        api_secret = settings.cloudinary_api_secret
    except ValueError as exc:
        raise AppError(
            code="configuration_error",
            message="Cloudinary is not configured",
            http_status=503,
        ) from exc

    created = _rows(
        service_client.client.table(CLIPS_TABLE)
        .insert(
            {
                "owner_user_id": current_user.id,
                "status": customer_state_machine.DRAFT,
                "caption": body.caption,
                "duration_s": body.duration_s,
            }
        )
        .execute()
    )
    if not created:
        raise AppError(
            code="internal_error",
            message="Failed to create clip draft",
            http_status=500,
        )
    clip_id = str(created[0]["id"])

    signed = build_signed_customer_clip_params(
        folder=f"customer-clips/{current_user.id}",
        public_id=clip_id,
        timestamp=int(time.time()),
        api_secret=api_secret,
        notification_url=settings.cloudinary_notification_url or None,
        folder_prefix=settings.cloudinary_folder_prefix,
    )

    status = customer_state_machine.start_screening(
        service_client, clip_id=clip_id, actor_id=current_user.id
    )

    return ClipCreateResponse(
        clip_id=clip_id,
        status=status,
        cloud_name=cloud_name,
        api_key=api_key,
        timestamp=int(signed["timestamp"]),
        signature=str(signed["signature"]),
        folder=str(signed["folder"]),
        allowed_formats=str(signed["allowed_formats"]),
        max_file_size=int(signed["max_file_size"]),
        eager=str(signed["eager"]),
        eager_async=str(signed["eager_async"]),
        duration=int(signed["duration"]),
        public_id=str(signed["public_id"]) if signed.get("public_id") else None,
        notification_url=(
            str(signed["notification_url"]) if signed.get("notification_url") else None
        ),
        eager_notification_url=(
            str(signed["eager_notification_url"]) if signed.get("eager_notification_url") else None
        ),
    )


@router.get("/mine", response_model=CustomerClipListResponse)
def list_mine(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> CustomerClipListResponse:
    flags.require_customer_clips_enabled(service_client)
    rows = _rows(
        service_client.client.table(CLIPS_TABLE)
        .select("*")
        .eq("owner_user_id", current_user.id)
        .order("created_at", desc=True)
        .execute()
    )
    return CustomerClipListResponse(items=[_clip_out(row) for row in rows])


@router.delete("/{clip_id}")
def delete_own_clip(
    clip_id: str,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> dict[str, str]:
    flags.require_customer_clips_enabled(service_client)
    clip = _own_clip(service_client, clip_id=clip_id, owner_user_id=current_user.id)
    status = str(clip.get("status") or "")
    if status not in {customer_state_machine.DRAFT, customer_state_machine.PENDING}:
        raise AppError(
            code="customer_clip_delete_forbidden",
            message="Only draft or pending clips can be deleted",
            http_status=409,
            details={"status": status},
        )
    service_client.client.table(CLIPS_TABLE).delete().eq("id", clip_id).execute()
    return {"status": "deleted", "clip_id": clip_id}


@router.get("", response_model=CustomerClipListResponse)
def public_feed(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 20,
    cursor: Annotated[str | None, Query()] = None,
) -> CustomerClipListResponse:
    flags.require_customer_clips_enabled(service_client)
    query = (
        service_client.client.table(CLIPS_TABLE)
        .select("*")
        .eq("status", customer_state_machine.PUBLISHED)
        .order("published_at", desc=True)
        .order("id", desc=True)
        .limit(limit + 1)
    )
    if cursor:
        published_at, _clip_id = _decode_cursor(cursor)
        query = query.lt("published_at", published_at)
    rows = _rows(query.execute())
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        last = rows[-1]
        if last.get("published_at"):
            next_cursor = _encode_cursor(str(last["published_at"]), str(last["id"]))
    return CustomerClipListResponse(items=[_clip_out(row) for row in rows], next_cursor=next_cursor)


@router.post("/{clip_id}/report", response_model=ReportResponse)
def report_clip(
    clip_id: str,
    body: ReportRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> ReportResponse:
    flags.require_customer_clips_enabled(service_client)
    published = _rows(
        service_client.client.table(CLIPS_TABLE)
        .select("id")
        .eq("id", clip_id)
        .eq("status", customer_state_machine.PUBLISHED)
        .maybe_single()
        .execute()
    )
    if not published:
        raise AppError(code="not_found", message="Not found", http_status=404)

    try:
        service_client.client.table(REPORTS_TABLE).insert(
            {"clip_id": clip_id, "reporter_id": current_user.id, "reason": body.reason}
        ).execute()
    except Exception:
        pass
    return ReportResponse(clip_id=clip_id, reported=True)