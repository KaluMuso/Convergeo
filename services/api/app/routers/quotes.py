"""RFQ quote lifecycle — submit, withdraw, compare (M11-P03)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal, Protocol

from app.core.auth import CurrentUser, get_current_user
from app.core.ratelimit import bump_rate_counter, get_client_ip, raise_rate_limited
from app.deps import get_supabase_client
from app.errors import AppError
from app.logging import error_fields
from app.routers.services_listings import ResponseTimeTier, _fetch_response_tiers
from app.routers.vendor_orders import _load_vendor_for_owner
from app.schemas.base import NgweeInt, StrictModel
from app.services.moderation.contact_strip import NOTICE_TOKEN
from app.services.moderation.private_text import public_shop_name, strip_private
from app.services.notifications.dedupe import build_dedupe_key, enqueue_outbox_row
from app.services.reviews.service_ratings import fetch_service_ratings
from app.services.rfq.broadcast import RFQ_MATCH_EVENT
from app.services.rfq.matching import (
    category_query_values,
    load_category_tree,
    load_job_areas,
    load_vendor_services,
    services_cover_job,
)
from app.services.rfq.notices import CHANNEL as NOTICE_CHANNEL
from app.services.rfq.notices import PRICE_RECEIVED_TEMPLATE
from app.services.rfq.quote_expiry import quote_effective_status
from fastapi import APIRouter, Depends, Request
from pydantic import Field

logger = logging.getLogger(__name__)

router = APIRouter(tags=["quotes"])

QUOTE_STATUSES = frozenset({"submitted", "accepted", "declined", "expired"})
COMPARE_VISIBLE_STATUSES = frozenset({"submitted", "accepted"})
JOB_QUOTABLE_STATUSES = frozenset({"open", "quoted"})
MATCHED_JOBS_LIMIT = 100

# Contact-stripping moderation (M11-P06). Applied ONLY on the pre-acceptance
# quote-submit message path (job status in JOB_QUOTABLE_STATUSES); once a quote
# is accepted the job leaves that set and messages flow untouched.
CONTACT_STRIP_ACTION = "quote.contact_stripped"
CONTACT_EVASION_FLAG_REASON = "rfq_contact_evasion"
CONTACT_EVASION_FLAG_THRESHOLD = 3
# System actor for moderation audit rows (audit_log.actor is nullable, no FK).
MODERATION_ACTOR_ID = "00000000-0000-0000-0000-000000000001"


class _ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


class SubmitQuoteRequest(StrictModel):
    amount_ngwee: NgweeInt = Field(gt=0)
    message: str | None = Field(default=None, max_length=4000)
    validity_days: int = Field(default=7, ge=1, le=30)


class DeclineQuoteRequest(StrictModel):
    reason: str | None = Field(default=None, max_length=2000)


class QuoteProviderSummary(StrictModel):
    vendor_id: str
    slug: str
    display_name: str
    preferred_badge: bool = False
    rating_avg: float | None = None
    rating_count: int = 0
    response_time_tier: ResponseTimeTier | None = None


class QuoteItem(StrictModel):
    id: str
    job_id: str
    provider_vendor_id: str
    amount_ngwee: int
    message: str | None
    status: str
    expires_at: str | None
    created_at: str
    provider: QuoteProviderSummary | None = None


class JobQuotesResponse(StrictModel):
    job_id: str
    view: Literal["provider_own", "customer_compare"]
    items: list[QuoteItem]


class SubmitQuoteResponse(StrictModel):
    quote: QuoteItem


class QuoteActionResponse(StrictModel):
    quote: QuoteItem


class MatchedJobItem(StrictModel):
    id: str
    category: str
    category_label: str
    service_area: str | None
    description: str
    preferred_date: str | None
    budget_band_min_ngwee: int | None
    budget_band_max_ngwee: int | None
    status: str
    created_at: str
    own_quote: QuoteItem | None = None


class MatchedJobsResponse(StrictModel):
    items: list[MatchedJobItem]


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return None


def _parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _rate_limit_quotes(request: Request, user_id: str, service_client: _ServiceRoleClient) -> None:
    ip = get_client_ip(request)
    allowed_ip, retry_ip = bump_rate_counter(
        scope="quotes_ip",
        key=ip,
        window=timedelta(minutes=1),
        limit=40,
        client=service_client.client,
    )
    if not allowed_ip:
        raise_rate_limited(
            retry_after=retry_ip,
            message_key="services.quotes.errors.rateLimited",
            message="Too many quote requests",
        )
    allowed_user, retry_user = bump_rate_counter(
        scope="quotes_user",
        key=user_id,
        window=timedelta(minutes=1),
        limit=15,
        client=service_client.client,
    )
    if not allowed_user:
        raise_rate_limited(
            retry_after=retry_user,
            message_key="services.quotes.errors.rateLimited",
            message="Too many quote requests",
        )


def _load_job(client: Any, job_id: str) -> dict[str, Any]:
    response = client.table("jobs").select("*").eq("id", job_id).maybe_single().execute()
    row = _single_row(response)
    if row is None:
        raise AppError(code="not_found", message="Job not found", http_status=404)
    return row


def _provider_notified_for_job(client: Any, *, job_id: str, vendor_id: str) -> bool:
    # notification_outbox has no event_type/entity_id columns — enqueue_outbox_row
    # folds them into dedupe_key ({event}:{entity}:{channel}). RFQ broadcasts always
    # enqueue on the whatsapp channel, so match that row's dedupe_key exactly.
    entity_id = f"{job_id}:{vendor_id}"
    dedupe_key = build_dedupe_key(RFQ_MATCH_EVENT, entity_id, "whatsapp")
    response = (
        client.table("notification_outbox")
        .select("id")
        .eq("dedupe_key", dedupe_key)
        .limit(1)
        .execute()
    )
    return bool(_rows(response))


def _assert_provider_matched(
    service_client: _ServiceRoleClient,
    *,
    job: dict[str, Any],
    vendor_id: str,
) -> None:
    client = service_client.client
    job_id = str(job["id"])
    if _provider_notified_for_job(client, job_id=job_id, vendor_id=vendor_id):
        return
    if not services_cover_job(
        load_vendor_services(client, vendor_id),
        load_category_tree(client),
        category=str(job.get("category", "")),
        service_area=load_job_areas(client, [job_id]).get(job_id, ""),
    ):
        raise AppError(
            code="forbidden",
            message="Provider was not matched to this job",
            http_status=403,
            details={"message_key": "services.quotes.errors.notMatched"},
        )


def _serialize_quote_row(row: dict[str, Any], *, now: datetime | None = None) -> QuoteItem:
    return QuoteItem(
        id=str(row["id"]),
        job_id=str(row["job_id"]),
        provider_vendor_id=str(row["provider_vendor_id"]),
        amount_ngwee=int(row["amount_ngwee"]),
        message=row.get("message"),
        status=quote_effective_status(row, now=now),
        expires_at=str(row["expires_at"]) if row.get("expires_at") else None,
        created_at=str(row["created_at"]),
        provider=None,
    )


def _load_quote(client: Any, quote_id: str) -> dict[str, Any]:
    response = client.table("job_quotes").select("*").eq("id", quote_id).maybe_single().execute()
    row = _single_row(response)
    if row is None:
        raise AppError(code="not_found", message="Quote not found", http_status=404)
    return row


def _quote_is_compare_visible(row: dict[str, Any], *, now: datetime | None = None) -> bool:
    status = str(row.get("status", ""))
    if status not in COMPARE_VISIBLE_STATUSES:
        return False
    if status == "accepted":
        return True
    expires_at = _parse_timestamp(str(row["expires_at"]) if row.get("expires_at") else None)
    instant = now or datetime.now(tz=UTC)
    if expires_at is not None and expires_at <= instant:
        return False
    return True


def _enrich_quotes_for_compare(
    client: Any,
    quote_rows: list[dict[str, Any]],
    *,
    now: datetime | None = None,
) -> list[QuoteItem]:
    vendor_ids = sorted(
        {str(row["provider_vendor_id"]) for row in quote_rows if row.get("provider_vendor_id")}
    )
    if not vendor_ids:
        return []

    vendors_response = (
        client.table("vendors")
        .select("id, slug, display_name, preferred_badge")
        .in_("id", vendor_ids)
        .execute()
    )
    vendors_by_id = {str(row["id"]): row for row in _rows(vendors_response)}
    ratings = fetch_service_ratings(client, vendor_ids)
    response_tiers = _fetch_response_tiers(client, vendor_ids)

    items: list[QuoteItem] = []
    for row in quote_rows:
        vendor_id = str(row["provider_vendor_id"])
        vendor = vendors_by_id.get(vendor_id, {})
        rating_avg, rating_count = ratings.get(vendor_id, (None, 0))
        provider = QuoteProviderSummary(
            vendor_id=vendor_id,
            slug=str(vendor.get("slug", "")),
            display_name=public_shop_name(vendor.get("display_name")),
            preferred_badge=bool(vendor.get("preferred_badge")),
            rating_avg=rating_avg,
            rating_count=rating_count,
            response_time_tier=response_tiers.get(vendor_id),
        )
        item = _serialize_quote_row(row, now=now)
        item = item.model_copy(update={"provider": provider})
        items.append(item)

    items.sort(
        key=lambda item: (
            item.amount_ngwee,
            -(item.provider.rating_avg or 0.0) if item.provider else 0.0,
            item.created_at,
        )
    )
    return items


def _filter_provider_own_quotes(
    quote_rows: list[dict[str, Any]],
    *,
    vendor_id: str,
) -> list[dict[str, Any]]:
    """API-layer rival isolation: providers see only their own quote rows."""
    own_rows = [row for row in quote_rows if str(row.get("provider_vendor_id")) == vendor_id]
    if len(own_rows) != len(quote_rows):
        # Defensive: service-role reads all rows; strip rivals before responding.
        pass
    return own_rows


def _maybe_mark_job_quoted(client: Any, job_id: str) -> None:
    client.table("jobs").update({"status": "quoted"}).eq("id", job_id).eq(
        "status", "open"
    ).execute()


def _tell_customer_about_price(
    client: Any, *, job: dict[str, Any], vendor: dict[str, Any], quote_id: str, expires_at: datetime
) -> None:
    """The price is saved by now, so a failed message is logged and does not fail the request."""
    customer_id = str(job.get("customer_id") or "")
    if not customer_id:
        return
    try:
        enqueue_outbox_row(
            client,
            event_type=PRICE_RECEIVED_TEMPLATE,
            # A new price on the same job replaces the row, so the expiry tells them apart.
            entity_id=f"{quote_id}-{int(expires_at.timestamp())}",
            channel=NOTICE_CHANNEL,
            template=PRICE_RECEIVED_TEMPLATE,
            payload={
                "job_id": str(job["id"]),
                "provider_name": public_shop_name(vendor.get("display_name")) or "A provider",
                "recipient_id": customer_id,
            },
        )
    except Exception:
        logger.warning("price received message was not queued", extra=error_fields())


def _count_contact_evasions(client: Any, vendor_id: str) -> int:
    response = (
        client.table("audit_log")
        .select("id")
        .eq("action", CONTACT_STRIP_ACTION)
        .eq("entity_type", "vendor")
        .eq("entity_id", vendor_id)
        .execute()
    )
    return len(_rows(response))


def _maybe_flag_contact_evasion(client: Any, *, vendor_id: str, reporter_user_id: str) -> None:
    """Flag the provider once logged evasions reach the threshold (idempotent)."""
    if _count_contact_evasions(client, vendor_id) < CONTACT_EVASION_FLAG_THRESHOLD:
        return
    existing = (
        client.table("flags")
        .select("id")
        .eq("entity_type", "vendor")
        .eq("entity_id", vendor_id)
        .eq("reason", CONTACT_EVASION_FLAG_REASON)
        .eq("status", "open")
        .limit(1)
        .execute()
    )
    if _rows(existing):
        return
    client.table("flags").insert(
        {
            "entity_type": "vendor",
            "entity_id": vendor_id,
            "reason": CONTACT_EVASION_FLAG_REASON,
            "reporter_user_id": reporter_user_id,
            "status": "open",
        }
    ).execute()


def _record_contact_evasion(
    client: Any,
    *,
    vendor_id: str,
    job_id: str,
    reporter_user_id: str,
    stripped_spans: list[str],
    hit_count: int,
) -> None:
    """Log stripped originals server-side (never shown to counterparty) then flag."""
    client.table("audit_log").insert(
        {
            "actor": MODERATION_ACTOR_ID,
            "action": CONTACT_STRIP_ACTION,
            "entity_type": "vendor",
            "entity_id": vendor_id,
            "before": None,
            "after": {
                "job_id": job_id,
                "hit_count": hit_count,
                "stripped": stripped_spans,
            },
        }
    ).execute()
    _maybe_flag_contact_evasion(client, vendor_id=vendor_id, reporter_user_id=reporter_user_id)


def _clean_pre_acceptance_message(
    client: Any,
    *,
    message: str | None,
    vendor_id: str,
    job_id: str,
    reporter_user_id: str,
) -> str | None:
    """Strip contact info from a pre-acceptance quote message; log + flag evasion."""
    if not message:
        return None
    result = strip_private(message, NOTICE_TOKEN)
    if result.hit_count > 0:
        _record_contact_evasion(
            client,
            vendor_id=vendor_id,
            job_id=job_id,
            reporter_user_id=reporter_user_id,
            stripped_spans=result.stripped_spans,
            hit_count=result.hit_count,
        )
    return result.clean_text.strip() or None


def matched_job_item(
    job: dict[str, Any], *, area: str, label: str, own_quote: QuoteItem | None
) -> MatchedJobItem:
    return MatchedJobItem(
        id=str(job["id"]),
        category=str(job.get("category", "")),
        category_label=label,
        service_area=area or None,
        description=str(job.get("description", "")),
        preferred_date=str(job["preferred_date"]) if job.get("preferred_date") else None,
        budget_band_min_ngwee=job.get("budget_band_min_ngwee"),
        budget_band_max_ngwee=job.get("budget_band_max_ngwee"),
        status=str(job.get("status", "")),
        created_at=str(job.get("created_at", "")),
        own_quote=own_quote,
    )


@router.get("/provider/jobs", response_model=MatchedJobsResponse)
def list_matched_jobs(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> MatchedJobsResponse:
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    vendor_id = str(vendor["id"])
    client = service_client.client

    quotes_response = (
        client.table("job_quotes")
        .select("*")
        .eq("provider_vendor_id", vendor_id)
        .order("created_at", desc=True)
        .limit(MATCHED_JOBS_LIMIT)
        .execute()
    )
    own_quotes_by_job = {
        str(row["job_id"]): _serialize_quote_row(row) for row in _rows(quotes_response)
    }

    tree = load_category_tree(client)
    # A suspended shop can follow its own quotes but is not offered new jobs.
    is_active = str(vendor.get("status", "")) == "active"
    services = load_vendor_services(client, vendor_id) if is_active else []
    jobs_by_id: dict[str, dict[str, Any]] = {}
    if own_quotes_by_job:
        for job in _rows(
            client.table("jobs")
            .select("*")
            .in_("id", sorted(own_quotes_by_job))
            .in_("status", sorted(JOB_QUOTABLE_STATUSES))
            .execute()
        ):
            jobs_by_id[str(job["id"])] = job
    if services:
        categories = {
            slug for service in services for slug in tree.related(str(service.get("category")))
        }
        for job in _rows(
            client.table("jobs")
            .select("*")
            .in_("status", sorted(JOB_QUOTABLE_STATUSES))
            .in_("category", category_query_values(categories))
            .order("created_at", desc=True)
            .limit(MATCHED_JOBS_LIMIT)
            .execute()
        ):
            if str(job.get("customer_id")) != current_user.id:
                jobs_by_id.setdefault(str(job["id"]), job)

    areas = load_job_areas(client, sorted(jobs_by_id))
    items: list[MatchedJobItem] = []
    for job in sorted(
        jobs_by_id.values(), key=lambda row: str(row.get("created_at", "")), reverse=True
    ):
        job_id = str(job["id"])
        category = str(job.get("category", ""))
        area = areas.get(job_id, "")
        if job_id not in own_quotes_by_job and not services_cover_job(
            services, tree, category=category, service_area=area
        ):
            continue
        items.append(
            matched_job_item(
                job, area=area, label=tree.label(category), own_quote=own_quotes_by_job.get(job_id)
            )
        )
    return MatchedJobsResponse(items=items)


@router.post("/jobs/{job_id}/quotes", response_model=SubmitQuoteResponse)
def submit_quote(
    job_id: str,
    body: SubmitQuoteRequest,
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> SubmitQuoteResponse:
    _rate_limit_quotes(request, current_user.id, service_client)
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    if str(vendor.get("status", "")) != "active":
        raise AppError(
            code="forbidden",
            message="Vendor must be active to submit quotes",
            http_status=403,
        )

    job = _load_job(service_client.client, job_id)
    status = str(job.get("status", ""))
    if status not in JOB_QUOTABLE_STATUSES:
        raise AppError(
            code="invalid_transition",
            message="Job is not accepting quotes",
            http_status=409,
            details={"status": status},
        )

    if str(job.get("customer_id")) == current_user.id:
        raise AppError(
            code="forbidden",
            message="You can't quote on your own job",
            http_status=403,
        )

    vendor_id = str(vendor["id"])
    _assert_provider_matched(service_client, job=job, vendor_id=vendor_id)

    existing = (
        service_client.client.table("job_quotes")
        .select("id, status, amount_ngwee, expires_at")
        .eq("job_id", job_id)
        .eq("provider_vendor_id", vendor_id)
        .maybe_single()
        .execute()
    )
    existing_row = _single_row(existing)
    if existing_row is not None and quote_effective_status(existing_row) in {
        "submitted",
        "accepted",
    }:
        raise AppError(
            code="conflict",
            message="You already have an active quote on this job",
            http_status=409,
        )

    # Pre-acceptance disintermediation guard: strip contact info before persist.
    # This path is reachable only while the job is quotable (open/quoted) — i.e.
    # strictly pre-acceptance — so post-acceptance messages are never stripped.
    clean_message = _clean_pre_acceptance_message(
        service_client.client,
        message=body.message,
        vendor_id=vendor_id,
        job_id=job_id,
        reporter_user_id=str(job["customer_id"]),
    )

    replaced = {
        key: (existing_row or {}).get(key) for key in ("status", "amount_ngwee", "expires_at")
    }
    expires_at = datetime.now(tz=UTC) + timedelta(days=body.validity_days)
    values = {
        "amount_ngwee": body.amount_ngwee,
        "message": clean_message,
        "status": "submitted",
        "expires_at": expires_at.isoformat(),
    }
    table = service_client.client.table("job_quotes")
    if existing_row is None:
        response = table.insert(
            {"job_id": job_id, "provider_vendor_id": vendor_id, **values}
        ).execute()
    else:
        # One quote per provider and job (unique in the database), so a new price after a
        # declined, withdrawn or expired one replaces it.
        replace = (
            table.update(values)
            .eq("id", str(existing_row["id"]))
            .eq("status", str(existing_row["status"]))
        )
        if existing_row.get("expires_at"):
            replace = replace.eq("expires_at", existing_row["expires_at"])
        response = replace.execute()
    row = _single_row(response)
    if row is None and existing_row is not None:
        raise AppError(
            code="conflict",
            message="This quote just changed. Reload and try again",
            http_status=409,
        )
    if row is None:
        raise AppError(
            code="internal_error",
            message="Failed to create quote",
            http_status=500,
        )

    if existing_row is not None:
        # The row is reused, so the price it replaces is kept here.
        service_client.client.table("audit_log").insert(
            {
                "actor": current_user.id,
                "action": "quote.replaced",
                "entity_type": "job_quote",
                "entity_id": str(existing_row["id"]),
                "before": replaced,
                "after": {
                    "status": "submitted",
                    "amount_ngwee": body.amount_ngwee,
                    "expires_at": expires_at.isoformat(),
                },
            }
        ).execute()

    _maybe_mark_job_quoted(service_client.client, job_id)
    _tell_customer_about_price(
        service_client.client,
        job=job,
        vendor=vendor,
        quote_id=str(row["id"]),
        expires_at=expires_at,
    )
    return SubmitQuoteResponse(quote=_serialize_quote_row(row))


@router.get("/jobs/{job_id}/quotes", response_model=JobQuotesResponse)
def list_job_quotes(
    job_id: str,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> JobQuotesResponse:
    job = _load_job(service_client.client, job_id)
    client = service_client.client
    read_now = datetime.now(tz=UTC)

    is_owner = str(job.get("customer_id")) == current_user.id
    vendor: dict[str, Any] | None = None
    if not is_owner:
        try:
            vendor = _load_vendor_for_owner(service_client, current_user.id)
        except AppError as exc:
            if exc.http_status == 403:
                raise AppError(
                    code="forbidden",
                    message="You may not view quotes for this job",
                    http_status=403,
                ) from exc
            raise

    quotes_response = client.table("job_quotes").select("*").eq("job_id", job_id).execute()
    quote_rows = _rows(quotes_response)

    if is_owner:
        visible_rows = [row for row in quote_rows if _quote_is_compare_visible(row, now=read_now)]
        items = _enrich_quotes_for_compare(client, visible_rows, now=read_now)
        return JobQuotesResponse(job_id=job_id, view="customer_compare", items=items)

    assert vendor is not None
    vendor_id = str(vendor["id"])
    own_rows = _filter_provider_own_quotes(quote_rows, vendor_id=vendor_id)
    if not own_rows:
        _assert_provider_matched(service_client, job=job, vendor_id=vendor_id)
    items = [_serialize_quote_row(row, now=read_now) for row in own_rows]
    return JobQuotesResponse(job_id=job_id, view="provider_own", items=items)


@router.post("/quotes/{quote_id}/withdraw", response_model=QuoteActionResponse)
def withdraw_quote(
    quote_id: str,
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> QuoteActionResponse:
    _rate_limit_quotes(request, current_user.id, service_client)
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    quote = _load_quote(service_client.client, quote_id)

    if str(quote.get("provider_vendor_id")) != str(vendor["id"]):
        raise AppError(
            code="forbidden",
            message="You may only withdraw your own quotes",
            http_status=403,
        )
    status = quote_effective_status(quote)
    if status != "submitted":
        raise AppError(
            code="invalid_transition",
            message="Only submitted quotes can be withdrawn",
            http_status=409,
            details={"status": status},
        )

    update_response = (
        service_client.client.table("job_quotes")
        .update({"status": "declined"})
        .eq("id", quote_id)
        .eq("status", "submitted")
        .execute()
    )
    updated = _single_row(update_response)
    if updated is None:
        quote = _load_quote(service_client.client, quote_id)
        if str(quote.get("status")) == "declined":
            return QuoteActionResponse(quote=_serialize_quote_row(quote))
        raise AppError(
            code="conflict",
            message="Quote status changed before withdrawal",
            http_status=409,
        )
    return QuoteActionResponse(quote=_serialize_quote_row(updated))


@router.post("/quotes/{quote_id}/decline", response_model=QuoteActionResponse)
def decline_quote(
    quote_id: str,
    body: DeclineQuoteRequest,
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> QuoteActionResponse:
    _rate_limit_quotes(request, current_user.id, service_client)
    quote = _load_quote(service_client.client, quote_id)
    job = _load_job(service_client.client, str(quote["job_id"]))

    if str(job.get("customer_id")) != current_user.id:
        raise AppError(
            code="forbidden",
            message="Only the job owner may decline quotes",
            http_status=403,
        )
    status = quote_effective_status(quote)
    if status != "submitted":
        raise AppError(
            code="invalid_transition",
            message="Only submitted quotes can be declined",
            http_status=409,
            details={"status": status},
        )

    update_payload: dict[str, Any] = {"status": "declined"}
    if body.reason:
        prefix = "[declined] "
        existing = quote.get("message")
        note = f"{prefix}{strip_private(body.reason, NOTICE_TOKEN).clean_text}"
        if isinstance(existing, str) and existing.strip():
            update_payload["message"] = f"{existing}\n\n{note}"
        else:
            update_payload["message"] = note

    update_response = (
        service_client.client.table("job_quotes")
        .update(update_payload)
        .eq("id", quote_id)
        .eq("status", "submitted")
        .execute()
    )
    updated = _single_row(update_response)
    if updated is None:
        quote = _load_quote(service_client.client, quote_id)
        if str(quote.get("status")) == "declined":
            return QuoteActionResponse(quote=_serialize_quote_row(quote))
        raise AppError(
            code="conflict",
            message="Quote status changed before decline",
            http_status=409,
        )
    return QuoteActionResponse(quote=_serialize_quote_row(updated))
