from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID

from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
from app.core.auth import CurrentUser, require_role
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router as admin_router
from app.routers.vendor_licences import REGULATED_CLASSES
from app.services.kyc.document_evidence import (
    KYC_DOCS_BUCKET,
    validate_kyc_document_evidence,
    validate_kyc_document_paths,
)
from app.services.kyc.state_machine import (
    ServiceRoleClient,
    transition_approve,
    transition_reject,
    transition_revoke,
    transition_start_review,
    transition_suspend,
)
from app.services.notifications.dedupe import enqueue_outbox_row
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

# Queue shows records awaiting a decision (legacy `pending` mapped in state machine).
REVIEW_QUEUE_STATUSES = ("submitted", "under_review")

SIGNED_URL_TTL_SECONDS = 300

SLA_ON_TRACK_HOURS = 24
SLA_DUE_SOON_HOURS = 72

LICENSE_BODIES = frozenset(
    {
        "PACRA",
        "ZAMRA",
        "HPCZ",
        "ZIEA",
        "RTSA",
        "ZEMA",
        "ERB",
        "WARMA",
        "TCZ",
        "OTHER",
    }
)
LicenseBody = Literal[
    "PACRA", "ZAMRA", "HPCZ", "ZIEA", "RTSA", "ZEMA", "ERB", "WARMA", "TCZ", "OTHER"
]

SlaBadge = Literal["on_track", "due_soon", "overdue"]
RejectReasonTemplate = Literal[
    "blurry_document",
    "name_mismatch",
    "expired_id",
    "incomplete_submission",
    "other",
]

kyc_router = APIRouter(prefix="/kyc", tags=["admin-kyc"])


class KycQueueItem(BaseModel):
    id: UUID
    vendor_id: UUID
    vendor_display_name: str
    vendor_slug: str
    tier: int
    status: str
    updated_at: datetime
    sla_badge: SlaBadge
    age_hours: float


class SignedDocUrl(BaseModel):
    path: str
    doc_type: Literal["nrc", "selfie", "other"]
    signed_url: str | None
    expires_at: datetime | None
    ttl_seconds: int


class MomoNameMatchOut(BaseModel):
    phone: str
    operator: str
    resolved_name: str | None
    legal_name: str
    match_score: float
    matched: bool


class KycDetailOut(BaseModel):
    id: UUID
    vendor_id: UUID
    vendor_display_name: str
    vendor_slug: str
    vendor_status: str
    vendor_owner_user_id: UUID
    tier: int
    status: str
    reviewer_notes: str | None
    reviewed_by: UUID | None = None
    reviewed_at: datetime | None = None
    decision_reason: str | None = None
    lifecycle_reason: str | None = None
    momo_name_match: MomoNameMatchOut | None
    documents: list[SignedDocUrl]
    updated_at: datetime
    sla_badge: SlaBadge
    age_hours: float
    docs_available: bool


class KycChecklistIn(BaseModel):
    """The reviewer's 4-point check. Approve is refused unless all four are true."""

    model_config = ConfigDict(extra="forbid", strict=True)

    nrc_legible: bool = False
    name_matches: bool = False
    selfie_matches: bool = False
    not_expired: bool = False


def require_complete_checklist(checklist: KycChecklistIn | None) -> None:
    """Server-side gate: the UI disables Approve, but the API must not trust that."""
    values = checklist.model_dump() if checklist is not None else {}
    missing = [
        key
        for key in ("nrc_legible", "name_matches", "selfie_matches", "not_expired")
        if not values.get(key)
    ]
    if missing:
        raise AppError(
            code="kyc_checklist_incomplete",
            message="All four review checks must be ticked before a vendor is approved",
            http_status=422,
            details={"missing": missing},
        )


class ApproveKycRequest(BaseModel):
    checklist: KycChecklistIn | None = None
    reviewer_notes: str | None = Field(default=None, max_length=2000)
    expiry_date: date | None = None
    license_body: LicenseBody | None = None
    regulated_class: str | None = Field(default=None, max_length=64)
    licence_number: str | None = Field(default=None, min_length=3, max_length=120)

    @model_validator(mode="after")
    def validate_tier2_license_fields(self) -> ApproveKycRequest:
        # Tier is validated against the KYC record in the endpoint; this validator
        # only enforces field pairing when any licence field is supplied.
        licence_fields = (
            self.expiry_date,
            self.license_body,
            self.regulated_class,
            self.licence_number,
        )
        if any(field is not None for field in licence_fields) and self.expiry_date is None:
            raise ValueError("expiry_date is required when recording a regulator licence")
        if self.license_body is not None and self.license_body not in LICENSE_BODIES:
            raise ValueError("license_body must be a known regulator enum value")
        if self.regulated_class is not None and self.regulated_class not in REGULATED_CLASSES:
            raise ValueError("regulated_class must be a known regulated category")
        return self


class StartReviewRequest(BaseModel):
    lifecycle_reason: str | None = Field(default=None, max_length=2000)


class SuspendKycRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


class RevokeKycRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


class RejectKycRequest(BaseModel):
    reason_template: RejectReasonTemplate
    free_text: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def require_free_text_for_other(self) -> RejectKycRequest:
        if self.reason_template == "other" and not (self.free_text and self.free_text.strip()):
            raise ValueError("free_text is required when reason_template is other")
        return self


class OrphanedTierItem(BaseModel):
    vendor_id: UUID
    slug: str
    display_name: str
    vendor_status: str
    stored_kyc_tier: int
    vendor_updated_at: datetime | None = None
    kyc_record_count: int
    approved_kyc_record_count: int


def _default_docs_requested() -> list[Literal["nrc", "selfie"]]:
    return ["nrc", "selfie"]


class RequestResubmitRequest(BaseModel):
    reason_template: RejectReasonTemplate
    free_text: str | None = Field(default=None, max_length=2000)
    docs_requested: list[Literal["nrc", "selfie"]] = Field(default_factory=_default_docs_requested)

    @model_validator(mode="after")
    def require_free_text_for_other(self) -> RequestResubmitRequest:
        if self.reason_template == "other" and not (self.free_text and self.free_text.strip()):
            raise ValueError("free_text is required when reason_template is other")
        return self


class KycDecisionResponse(BaseModel):
    kyc_record_id: UUID
    vendor_id: UUID
    vendor_status: str
    kyc_record_status: str
    notification_enqueued: bool


def _table(client: ServiceRoleClient, name: str) -> Any:
    return client.client.table(name)


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, str):
        normalized = value.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    raise AppError(
        code="internal_error",
        message="Invalid timestamp in KYC record",
        http_status=500,
    )


def compute_sla_badge(
    updated_at: datetime, *, now: datetime | None = None
) -> tuple[SlaBadge, float]:
    reference = now or datetime.now(UTC)
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=UTC)
    age = reference - updated_at
    age_hours = age.total_seconds() / 3600.0
    if age_hours < SLA_ON_TRACK_HOURS:
        return "on_track", age_hours
    if age_hours < SLA_DUE_SOON_HOURS:
        return "due_soon", age_hours
    return "overdue", age_hours


def classify_doc_type(path: str) -> Literal["nrc", "selfie", "other"]:
    lowered = path.lower()
    if "nrc" in lowered:
        return "nrc"
    if "selfie" in lowered:
        return "selfie"
    return "other"


def _build_reviewer_notes(
    *,
    reason_template: str,
    free_text: str | None,
    prefix: str | None = None,
) -> str:
    parts: list[str] = []
    if prefix:
        parts.append(prefix)
    parts.append(f"template:{reason_template}")
    if free_text and free_text.strip():
        parts.append(free_text.strip())
    return " | ".join(parts)


def _kyc_doc_priority(path: str) -> tuple[int, str]:
    doc_type = classify_doc_type(path)
    if doc_type == "nrc":
        return (0, path)
    if doc_type == "selfie":
        return (1, path)
    return (2, path)


def _signed_url_from_result(
    result: dict[str, Any],
    *,
    reference: datetime,
    path: str,
) -> SignedDocUrl:
    signed_url = result.get("signedURL") or result.get("signedUrl") or result.get("signed_url")
    expires_in = result.get("expires_in") or result.get("expiresIn")
    if isinstance(expires_in, int | float):
        expires_at = reference + timedelta(seconds=int(expires_in))
    else:
        expires_at = reference + timedelta(seconds=SIGNED_URL_TTL_SECONDS)
    return SignedDocUrl(
        path=path,
        doc_type=classify_doc_type(path),
        signed_url=str(signed_url) if signed_url else None,
        expires_at=expires_at,
        ttl_seconds=SIGNED_URL_TTL_SECONDS,
    )


def _sign_single_kyc_path(bucket: Any, path: str, reference: datetime) -> tuple[SignedDocUrl, bool]:
    try:
        result = bucket.create_signed_url(path, SIGNED_URL_TTL_SECONDS)
        if isinstance(result, dict):
            return _signed_url_from_result(result, reference=reference, path=path), True
    except Exception:
        pass
    return (
        SignedDocUrl(
            path=path,
            doc_type=classify_doc_type(path),
            signed_url=None,
            expires_at=None,
            ttl_seconds=SIGNED_URL_TTL_SECONDS,
        ),
        False,
    )


def _parse_batch_signed_urls(
    payload: Any,
    *,
    ordered_paths: list[str],
    reference: datetime,
) -> list[SignedDocUrl] | None:
    if not isinstance(payload, (dict, list)):
        return None
    rows: list[dict[str, Any]]
    if isinstance(payload, dict):
        data = payload.get("data") or payload.get("signedUrls") or payload.get("signed_urls")
        if not isinstance(data, list):
            return None
        rows = [row for row in data if isinstance(row, dict)]
    else:
        rows = [row for row in payload if isinstance(row, dict)]
    if not rows:
        return None

    by_path: dict[str, dict[str, Any]] = {}
    for row in rows:
        row_path = row.get("path")
        if isinstance(row_path, str):
            by_path[row_path] = row

    documents: list[SignedDocUrl] = []
    for path in ordered_paths:
        match = by_path.get(path)
        if match is None:
            return None
        documents.append(_signed_url_from_result(match, reference=reference, path=path))
    return documents


def sign_kyc_documents(
    service_client: ServiceRoleClient,
    paths: list[str],
    *,
    now: datetime | None = None,
) -> tuple[list[SignedDocUrl], bool]:
    reference = now or datetime.now(UTC)
    ordered_paths = sorted(paths, key=_kyc_doc_priority)
    if not ordered_paths:
        return [], False

    storage = getattr(service_client.client, "storage", None)
    if storage is None:
        return [
            SignedDocUrl(
                path=path,
                doc_type=classify_doc_type(path),
                signed_url=None,
                expires_at=None,
                ttl_seconds=SIGNED_URL_TTL_SECONDS,
            )
            for path in ordered_paths
        ], False

    bucket = storage.from_(KYC_DOCS_BUCKET)
    batch_sign = getattr(bucket, "create_signed_urls", None)
    if callable(batch_sign):
        try:
            batch_result = batch_sign(ordered_paths, SIGNED_URL_TTL_SECONDS)
            batched = _parse_batch_signed_urls(
                batch_result,
                ordered_paths=ordered_paths,
                reference=reference,
            )
            if batched is not None:
                docs_available = all(doc.signed_url for doc in batched)
                return batched, docs_available
        except Exception:
            pass

    max_workers = min(8, len(ordered_paths))
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        signed = list(
            pool.map(
                lambda path: _sign_single_kyc_path(bucket, path, reference),
                ordered_paths,
            )
        )
    documents = [doc for doc, _ in signed]
    docs_available = all(available for _, available in signed)
    return documents, docs_available


async def sign_kyc_documents_async(
    service_client: ServiceRoleClient,
    paths: list[str],
    *,
    now: datetime | None = None,
) -> tuple[list[SignedDocUrl], bool]:
    return await asyncio.to_thread(sign_kyc_documents, service_client, paths, now=now)


def ensure_can_approve_shop(user: CurrentUser) -> None:
    """Only a full admin may approve a shop's ID check; every approval path calls this.

    Moderators and custom roles with ``vendors.manage`` can still review, reject and
    ask for new documents.
    """
    if not user.roles.intersection({"admin", "superadmin"}):
        raise AppError(
            code="forbidden",
            message="Only an admin can approve a vendor",
            http_status=403,
        )


def record_kyc_documents_viewed(
    recorder: AdminAuditRecorder,
    *,
    kyc_record_id: str,
    vendor_id: str,
    paths: list[str],
) -> None:
    """Note who opened a shop's ID photos, before any link to them exists.

    Raises when the note cannot be saved, so photos are never shown unrecorded.
    Only the kinds of document are kept, never paths or links.
    """
    if not paths:
        return
    recorder.record(
        action="admin.kyc.view_documents",
        entity_type="kyc_record",
        entity_id=kyc_record_id,
        before=None,
        after={
            "vendor_id": vendor_id,
            "document_types": sorted(classify_doc_type(path) for path in paths),
        },
    )


def _serialize_momo_match(payload: dict[str, Any] | None) -> MomoNameMatchOut | None:
    if payload is None:
        return None
    return MomoNameMatchOut(
        phone=str(payload.get("phone", "")),
        operator=str(payload.get("operator", "")),
        resolved_name=(
            str(payload["resolved_name"]) if isinstance(payload.get("resolved_name"), str) else None
        ),
        legal_name=str(payload.get("legal_name", "")),
        match_score=float(payload.get("match_score", 0.0)),
        matched=bool(payload.get("matched")),
    )


def _enqueue_vendor_notification(
    service_client: ServiceRoleClient,
    *,
    event_type: str,
    entity_id: str,
    template: str,
    payload: dict[str, Any],
) -> bool:
    row = enqueue_outbox_row(
        service_client.client,
        event_type=event_type,
        entity_id=entity_id,
        channel="whatsapp",
        template=template,
        payload=payload,
    )
    return row is not None


def _load_kyc_record_row(
    service_client: ServiceRoleClient,
    kyc_record_id: str,
) -> dict[str, Any]:
    response = (
        _table(service_client, "kyc_records")
        .select(
            "id, vendor_id, tier, status, doc_storage_paths, momo_name_match, "
            "reviewer_notes, reviewed_by, reviewed_at, decision_reason, "
            "lifecycle_reason, updated_at"
        )
        .eq("id", kyc_record_id)
        .maybe_single()
        .execute()
    )
    # PostgREST's maybe_single() returns None (not an empty response) when no
    # row matches, so reading `.data` blindly turns an unknown id into a 500.
    data = response.data if response is not None else None
    row: dict[str, Any] | None
    if isinstance(data, dict):
        row = data
    elif isinstance(data, list) and data and isinstance(data[0], dict):
        row = data[0]
    else:
        row = None
    if row is None:
        raise AppError(code="not_found", message="KYC record not found", http_status=404)
    return row


def _load_vendor_row(service_client: ServiceRoleClient, vendor_id: str) -> dict[str, Any]:
    response = (
        _table(service_client, "vendors")
        .select("id, owner_user_id, slug, display_name, status, kyc_tier")
        .eq("id", vendor_id)
        .maybe_single()
        .execute()
    )
    # PostgREST's maybe_single() returns None (not an empty response) when no
    # row matches, so reading `.data` blindly turns an unknown id into a 500.
    data = response.data if response is not None else None
    row: dict[str, Any] | None
    if isinstance(data, dict):
        row = data
    elif isinstance(data, list) and data and isinstance(data[0], dict):
        row = data[0]
    else:
        row = None
    if row is None:
        raise AppError(code="not_found", message="Vendor not found", http_status=404)
    return row


def _audit_decision(
    recorder: AdminAuditRecorder,
    *,
    action: str,
    kyc_record_id: str,
    before: dict[str, Any],
    after: dict[str, Any],
    review_checklist: dict[str, bool] | None = None,
) -> None:
    recorder.record(
        action=action,
        entity_type="kyc_record",
        entity_id=kyc_record_id,
        before=before,
        # The reviewer's 4 checks are part of the decision evidence.
        after={**after, "review_checklist": review_checklist} if review_checklist else after,
    )


def _handle_kyc_decision(
    *,
    kyc_record_id: str,
    service_client: ServiceRoleClient,
    recorder: AdminAuditRecorder,
    action: str,
    before: dict[str, Any],
    after: dict[str, Any],
    event_type: str,
    template: str,
    notification_payload: dict[str, Any],
    review_checklist: dict[str, bool] | None = None,
) -> KycDecisionResponse:
    _audit_decision(
        recorder,
        action=action,
        kyc_record_id=kyc_record_id,
        before=before,
        after=after,
        review_checklist=review_checklist,
    )
    enqueued = _enqueue_vendor_notification(
        service_client,
        event_type=event_type,
        entity_id=kyc_record_id,
        template=template,
        payload=notification_payload,
    )
    return KycDecisionResponse(
        kyc_record_id=UUID(kyc_record_id),
        vendor_id=UUID(str(after["vendor"]["id"])),
        vendor_status=str(after["vendor"]["status"]),
        kyc_record_status=str(after["kyc_record"]["status"]),
        notification_enqueued=enqueued,
    )


def _snapshot_before_decision(
    service_client: ServiceRoleClient,
    *,
    vendor_id: str,
    kyc_row: dict[str, Any],
) -> dict[str, Any]:
    vendor = _load_vendor_row(service_client, vendor_id)
    return {
        "vendor": {
            "id": vendor["id"],
            "status": vendor["status"],
            "kyc_tier": vendor.get("kyc_tier"),
        },
        "kyc_record": {
            "id": kyc_row["id"],
            "status": kyc_row["status"],
            "tier": kyc_row["tier"],
            "reviewer_notes": kyc_row.get("reviewer_notes"),
        },
    }


def _require_tier2_license_fields(*, tier: int, body: ApproveKycRequest) -> None:
    if tier < 2:
        return
    missing: list[str] = []
    if body.expiry_date is None:
        missing.append("expiry_date")
    if body.license_body is None:
        missing.append("license_body")
    if not body.regulated_class:
        missing.append("regulated_class")
    if not body.licence_number:
        missing.append("licence_number")
    if missing:
        raise AppError(
            code="validation_error",
            message="Tier 2/3 KYC approval requires regulator licence details",
            http_status=422,
            details={"required": missing, "tier": tier},
        )


def _upsert_verified_licence_on_approve(
    service_client: ServiceRoleClient,
    *,
    vendor_id: str,
    actor_id: str,
    body: ApproveKycRequest,
) -> None:
    if body.expiry_date is None or body.license_body is None:
        return
    regulated_class = body.regulated_class
    licence_number = body.licence_number
    if not regulated_class or not licence_number:
        return

    now_iso = datetime.now(UTC).isoformat()
    existing = (
        _table(service_client, "vendor_licences")
        .select("id, status")
        .eq("vendor_id", vendor_id)
        .eq("regulated_class", regulated_class)
        .in_("status", ["pending", "verified"])
        .maybe_single()
        .execute()
    )
    existing_data = existing.data if existing is not None else None
    row = existing_data if isinstance(existing_data, dict) else None
    payload = {
        "vendor_id": vendor_id,
        "regulated_class": regulated_class,
        "regulator": body.license_body,
        "license_body": body.license_body,
        "licence_number": licence_number,
        "expires_on": body.expiry_date.isoformat(),
        "status": "verified",
        "verified_by": actor_id,
        "verified_at": now_iso,
        "reviewer_notes": body.reviewer_notes,
    }
    if row is not None:
        (_table(service_client, "vendor_licences").update(payload).eq("id", row["id"]).execute())
    else:
        _table(service_client, "vendor_licences").insert(payload).execute()


@kyc_router.get("/orphaned-tiers", response_model=list[OrphanedTierItem])
def list_orphaned_kyc_tiers(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> list[OrphanedTierItem]:
    """Report vendors with bare kyc_tier and no approved kyc_records. No auto-repair."""
    response = (
        _table(service_client, "kyc_orphaned_tier_report")
        .select(
            "vendor_id, slug, display_name, vendor_status, stored_kyc_tier, "
            "vendor_updated_at, kyc_record_count, approved_kyc_record_count"
        )
        .order("stored_kyc_tier", desc=True)
        .execute()
    )
    rows = response.data if isinstance(response.data, list) else []
    items: list[OrphanedTierItem] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        updated_raw = row.get("vendor_updated_at")
        updated_at = _parse_timestamp(updated_raw) if updated_raw else None
        items.append(
            OrphanedTierItem(
                vendor_id=UUID(str(row["vendor_id"])),
                slug=str(row["slug"]),
                display_name=str(row["display_name"]),
                vendor_status=str(row["vendor_status"]),
                stored_kyc_tier=int(row["stored_kyc_tier"]),
                vendor_updated_at=updated_at,
                kyc_record_count=int(row.get("kyc_record_count") or 0),
                approved_kyc_record_count=int(row.get("approved_kyc_record_count") or 0),
            )
        )
    return items


@kyc_router.get("", response_model=list[KycQueueItem])
def list_kyc_queue(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> list[KycQueueItem]:
    response = (
        _table(service_client, "kyc_records")
        .select("id, vendor_id, tier, status, updated_at")
        .in_("status", list(REVIEW_QUEUE_STATUSES))
        .order("updated_at", desc=False)
        .execute()
    )
    rows = response.data if isinstance(response.data, list) else []
    items: list[KycQueueItem] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        vendor = _load_vendor_row(service_client, str(row["vendor_id"]))
        updated_at = _parse_timestamp(row["updated_at"])
        sla_badge, age_hours = compute_sla_badge(updated_at)
        items.append(
            KycQueueItem(
                id=UUID(str(row["id"])),
                vendor_id=UUID(str(row["vendor_id"])),
                vendor_display_name=str(vendor["display_name"]),
                vendor_slug=str(vendor["slug"]),
                tier=int(row["tier"]),
                status=str(row["status"]),
                updated_at=updated_at,
                sla_badge=sla_badge,
                age_hours=round(age_hours, 2),
            )
        )
    return items


@kyc_router.get("/{kyc_record_id}")
def get_kyc_detail(
    kyc_record_id: UUID,
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> JSONResponse:
    row = _load_kyc_record_row(service_client, str(kyc_record_id))
    vendor = _load_vendor_row(service_client, str(row["vendor_id"]))
    paths_raw = row.get("doc_storage_paths")
    paths = [str(path) for path in paths_raw] if isinstance(paths_raw, list) else []
    validate_kyc_document_paths(
        vendor_id=str(row["vendor_id"]),
        tier=int(row["tier"]),
        paths=paths,
        require_complete=False,
    )
    record_kyc_documents_viewed(
        recorder,
        kyc_record_id=str(row["id"]),
        vendor_id=str(row["vendor_id"]),
        paths=paths,
    )
    documents, docs_available = sign_kyc_documents(service_client, paths)
    momo_raw = row.get("momo_name_match")
    momo = momo_raw if isinstance(momo_raw, dict) else None
    updated_at = _parse_timestamp(row["updated_at"])
    sla_badge, age_hours = compute_sla_badge(updated_at)
    reviewer_notes = row.get("reviewer_notes")
    reviewed_by = row.get("reviewed_by")
    reviewed_at_raw = row.get("reviewed_at")
    decision_reason = row.get("decision_reason")
    lifecycle_reason = row.get("lifecycle_reason")
    payload = KycDetailOut(
        id=UUID(str(row["id"])),
        vendor_id=UUID(str(row["vendor_id"])),
        vendor_display_name=str(vendor["display_name"]),
        vendor_slug=str(vendor["slug"]),
        vendor_status=str(vendor["status"]),
        vendor_owner_user_id=UUID(str(vendor["owner_user_id"])),
        tier=int(row["tier"]),
        status=str(row["status"]),
        reviewer_notes=str(reviewer_notes) if isinstance(reviewer_notes, str) else None,
        reviewed_by=UUID(str(reviewed_by)) if reviewed_by else None,
        reviewed_at=_parse_timestamp(reviewed_at_raw) if reviewed_at_raw else None,
        decision_reason=str(decision_reason) if isinstance(decision_reason, str) else None,
        lifecycle_reason=str(lifecycle_reason) if isinstance(lifecycle_reason, str) else None,
        momo_name_match=_serialize_momo_match(momo),
        documents=documents,
        updated_at=updated_at,
        sla_badge=sla_badge,
        age_hours=round(age_hours, 2),
        docs_available=docs_available,
    )
    return JSONResponse(
        content=payload.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )


@kyc_router.post("/{kyc_record_id}/start-review", response_model=KycDecisionResponse)
def start_kyc_review(
    kyc_record_id: UUID,
    body: StartReviewRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> KycDecisionResponse:
    record_id = str(kyc_record_id)
    row = _load_kyc_record_row(service_client, record_id)
    vendor_id = str(row["vendor_id"])
    before = _snapshot_before_decision(service_client, vendor_id=vendor_id, kyc_row=row)
    result = transition_start_review(
        actor_id=current_user.id,
        vendor_id=vendor_id,
        kyc_record_id=record_id,
        lifecycle_reason=body.lifecycle_reason,
        service_client=service_client,
    )
    vendor = _load_vendor_row(service_client, vendor_id)
    return _handle_kyc_decision(
        kyc_record_id=record_id,
        service_client=service_client,
        recorder=recorder,
        action="admin.kyc.start_review",
        before=before,
        after=result,
        event_type="kyc_under_review",
        template="kyc_under_review",
        notification_payload={
            "vendor_id": vendor_id,
            "owner_user_id": str(vendor["owner_user_id"]),
            "kyc_record_id": record_id,
        },
    )


@kyc_router.post("/{kyc_record_id}/approve", response_model=KycDecisionResponse)
def approve_kyc(
    kyc_record_id: UUID,
    body: ApproveKycRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> KycDecisionResponse:
    ensure_can_approve_shop(current_user)
    record_id = str(kyc_record_id)
    row = _load_kyc_record_row(service_client, record_id)
    vendor_id = str(row["vendor_id"])
    tier = int(row["tier"])
    require_complete_checklist(body.checklist)
    _require_tier2_license_fields(tier=tier, body=body)
    paths_raw = row.get("doc_storage_paths")
    paths = [str(path) for path in paths_raw] if isinstance(paths_raw, list) else []
    validate_kyc_document_evidence(
        service_client,
        vendor_id=vendor_id,
        tier=tier,
        paths=paths,
    )
    before = _snapshot_before_decision(service_client, vendor_id=vendor_id, kyc_row=row)
    result = transition_approve(
        actor_id=current_user.id,
        vendor_id=vendor_id,
        kyc_record_id=record_id,
        tier=tier,
        reviewer_notes=body.reviewer_notes,
        service_client=service_client,
    )
    _upsert_verified_licence_on_approve(
        service_client,
        vendor_id=vendor_id,
        actor_id=current_user.id,
        body=body,
    )
    vendor = _load_vendor_row(service_client, vendor_id)
    return _handle_kyc_decision(
        kyc_record_id=record_id,
        service_client=service_client,
        recorder=recorder,
        action="admin.kyc.approve",
        before=before,
        after=result,
        event_type="kyc_approved",
        template="kyc_approved",
        notification_payload={
            "vendor_id": vendor_id,
            "owner_user_id": str(vendor["owner_user_id"]),
            "kyc_record_id": record_id,
            "tier": tier,
        },
        review_checklist=body.checklist.model_dump() if body.checklist else None,
    )


@kyc_router.post("/{kyc_record_id}/reject", response_model=KycDecisionResponse)
def reject_kyc(
    kyc_record_id: UUID,
    body: RejectKycRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> KycDecisionResponse:
    record_id = str(kyc_record_id)
    row = _load_kyc_record_row(service_client, record_id)
    vendor_id = str(row["vendor_id"])
    before = _snapshot_before_decision(service_client, vendor_id=vendor_id, kyc_row=row)
    reviewer_notes = _build_reviewer_notes(
        reason_template=body.reason_template,
        free_text=body.free_text,
    )
    result = transition_reject(
        actor_id=current_user.id,
        vendor_id=vendor_id,
        kyc_record_id=record_id,
        reviewer_notes=reviewer_notes,
        service_client=service_client,
    )
    vendor = _load_vendor_row(service_client, vendor_id)
    return _handle_kyc_decision(
        kyc_record_id=record_id,
        service_client=service_client,
        recorder=recorder,
        action="admin.kyc.reject",
        before=before,
        after=result,
        event_type="kyc_rejected",
        template="kyc_rejected",
        notification_payload={
            "vendor_id": vendor_id,
            "owner_user_id": str(vendor["owner_user_id"]),
            "kyc_record_id": record_id,
            "reason_template": body.reason_template,
            "reviewer_notes": reviewer_notes,
        },
    )


@kyc_router.post("/{kyc_record_id}/request-resubmit", response_model=KycDecisionResponse)
def request_kyc_resubmit(
    kyc_record_id: UUID,
    body: RequestResubmitRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> KycDecisionResponse:
    record_id = str(kyc_record_id)
    row = _load_kyc_record_row(service_client, record_id)
    vendor_id = str(row["vendor_id"])
    before = _snapshot_before_decision(service_client, vendor_id=vendor_id, kyc_row=row)
    reviewer_notes = _build_reviewer_notes(
        reason_template=body.reason_template,
        free_text=body.free_text,
        prefix=f"resubmit_request:docs={','.join(body.docs_requested)}",
    )
    result = transition_reject(
        actor_id=current_user.id,
        vendor_id=vendor_id,
        kyc_record_id=record_id,
        reviewer_notes=reviewer_notes,
        service_client=service_client,
    )
    vendor = _load_vendor_row(service_client, vendor_id)
    return _handle_kyc_decision(
        kyc_record_id=record_id,
        service_client=service_client,
        recorder=recorder,
        action="admin.kyc.request_resubmit",
        before=before,
        after=result,
        event_type="kyc_resubmit_requested",
        template="kyc_resubmit_requested",
        notification_payload={
            "vendor_id": vendor_id,
            "owner_user_id": str(vendor["owner_user_id"]),
            "kyc_record_id": record_id,
            "reason_template": body.reason_template,
            "docs_requested": body.docs_requested,
            "reviewer_notes": reviewer_notes,
        },
    )


@kyc_router.post("/{kyc_record_id}/suspend", response_model=KycDecisionResponse)
def suspend_kyc(
    kyc_record_id: UUID,
    body: SuspendKycRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> KycDecisionResponse:
    record_id = str(kyc_record_id)
    row = _load_kyc_record_row(service_client, record_id)
    vendor_id = str(row["vendor_id"])
    before = _snapshot_before_decision(service_client, vendor_id=vendor_id, kyc_row=row)
    result = transition_suspend(
        actor_id=current_user.id,
        vendor_id=vendor_id,
        kyc_record_id=record_id,
        reason=body.reason.strip(),
        service_client=service_client,
    )
    vendor = _load_vendor_row(service_client, vendor_id)
    return _handle_kyc_decision(
        kyc_record_id=record_id,
        service_client=service_client,
        recorder=recorder,
        action="admin.kyc.suspend",
        before=before,
        after=result,
        event_type="kyc_suspended",
        template="kyc_suspended",
        notification_payload={
            "vendor_id": vendor_id,
            "owner_user_id": str(vendor["owner_user_id"]),
            "kyc_record_id": record_id,
            "reason": body.reason.strip(),
        },
    )


@kyc_router.post("/{kyc_record_id}/revoke", response_model=KycDecisionResponse)
def revoke_kyc(
    kyc_record_id: UUID,
    body: RevokeKycRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> KycDecisionResponse:
    record_id = str(kyc_record_id)
    row = _load_kyc_record_row(service_client, record_id)
    vendor_id = str(row["vendor_id"])
    before = _snapshot_before_decision(service_client, vendor_id=vendor_id, kyc_row=row)
    result = transition_revoke(
        actor_id=current_user.id,
        vendor_id=vendor_id,
        kyc_record_id=record_id,
        reason=body.reason.strip(),
        service_client=service_client,
    )
    vendor = _load_vendor_row(service_client, vendor_id)
    return _handle_kyc_decision(
        kyc_record_id=record_id,
        service_client=service_client,
        recorder=recorder,
        action="admin.kyc.revoke",
        before=before,
        after=result,
        event_type="kyc_revoked",
        template="kyc_revoked",
        notification_payload={
            "vendor_id": vendor_id,
            "owner_user_id": str(vendor["owner_user_id"]),
            "kyc_record_id": record_id,
            "reason": body.reason.strip(),
        },
    )


admin_router.include_router(kyc_router)
