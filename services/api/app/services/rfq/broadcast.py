"""RFQ provider matching and broadcast notifications (M11-P02)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from app.services.notifications.dedupe import enqueue_outbox_row
from app.services.reviews.service_ratings import fetch_service_ratings
from app.services.rfq.matching import (
    area_score,
    category_query_values,
    load_category_tree,
)

DEFAULT_BROADCAST_CAP = 8
CONFIG_KEY_BROADCAST_CAP = "rfq_broadcast_cap"
RFQ_MATCH_EVENT = "rfq_job_broadcast"
RFQ_MATCH_TEMPLATE = "rfq_job_broadcast"
RFQ_NO_MATCH_FLAG_REASON = "rfq_no_matching_providers"
SYSTEM_REPORTER_ID = "00000000-0000-0000-0000-000000000001"


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


@dataclass(frozen=True, slots=True)
class MatchedProvider:
    vendor_id: str
    service_id: str
    owner_user_id: str
    display_name: str
    preferred_badge: bool
    average_rating: float | None
    service_area: str | None
    rank_score: float


@dataclass(frozen=True, slots=True)
class BroadcastResult:
    job_id: str
    matched_count: int
    notified_count: int
    capped: bool
    no_match: bool
    admin_flagged: bool
    matched_vendor_ids: tuple[str, ...]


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


def _read_broadcast_cap(client: Any) -> int:
    response = (
        client.table("platform_config")
        .select("value")
        .eq("key", CONFIG_KEY_BROADCAST_CAP)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if not row:
        return DEFAULT_BROADCAST_CAP
    value = row.get("value")
    if isinstance(value, int) and value > 0:
        return value
    if isinstance(value, str) and value.isdigit():
        parsed = int(value)
        return parsed if parsed > 0 else DEFAULT_BROADCAST_CAP
    if isinstance(value, str) and value.startswith('"') and value.endswith('"'):
        inner = value[1:-1]
        if inner.isdigit():
            parsed = int(inner)
            return parsed if parsed > 0 else DEFAULT_BROADCAST_CAP
    return DEFAULT_BROADCAST_CAP


def _rank_provider(
    *,
    preferred_badge: bool,
    average_rating: float | None,
    proximity: float,
) -> float:
    badge_score = 1000.0 if preferred_badge else 0.0
    rating_score = (average_rating or 0.0) * 100.0
    return badge_score + rating_score + proximity


def match_providers(
    service_client: ServiceRoleClient,
    *,
    category: str,
    service_area: str,
    cap: int | None = None,
    exclude_owner_id: str | None = None,
) -> list[MatchedProvider]:
    """Active providers for a job's category and area, best first.

    ``cap=None`` returns every match; the broadcast passes the configured limit itself.
    ``exclude_owner_id`` leaves out shops owned by the person who posted the job.
    """
    client = service_client.client
    wanted = load_category_tree(client).related(category)
    services = _rows(
        client.table("services")
        .select("id, vendor_id, category, service_area, status")
        .eq("status", "active")
        .in_("category", category_query_values(wanted))
        .execute()
    )

    # One entry per vendor: the listing that covers the area best.
    best: dict[str, tuple[float, dict[str, Any]]] = {}
    for service in services:
        vendor_id = str(service.get("vendor_id") or "")
        if not vendor_id:
            continue
        score = area_score(service.get("service_area"), service_area)
        if score <= 0.0:
            continue
        if vendor_id not in best or score > best[vendor_id][0]:
            best[vendor_id] = (score, service)
    if not best:
        return []

    vendors = _rows(
        client.table("vendors")
        .select("id, owner_user_id, display_name, preferred_badge, status")
        .in_("id", sorted(best))
        .eq("status", "active")
        .execute()
    )
    ratings = fetch_service_ratings(client, [str(row["id"]) for row in vendors])

    candidates: list[MatchedProvider] = []
    for vendor in vendors:
        vendor_id = str(vendor["id"])
        owner_id = str(vendor.get("owner_user_id") or "")
        if exclude_owner_id and owner_id == exclude_owner_id:
            continue
        proximity, service = best[vendor_id]
        average_rating = ratings[vendor_id][0] if vendor_id in ratings else None
        preferred_badge = bool(vendor.get("preferred_badge"))
        area = service.get("service_area")
        candidates.append(
            MatchedProvider(
                vendor_id=vendor_id,
                service_id=str(service["id"]),
                owner_user_id=owner_id,
                display_name=str(vendor.get("display_name", "")),
                preferred_badge=preferred_badge,
                average_rating=average_rating,
                service_area=area if isinstance(area, str) else None,
                rank_score=_rank_provider(
                    preferred_badge=preferred_badge,
                    average_rating=average_rating,
                    proximity=proximity,
                ),
            )
        )

    candidates.sort(
        key=lambda item: (
            -item.rank_score,
            -(item.average_rating or 0.0),
            item.display_name.lower(),
        )
    )
    return candidates if cap is None else candidates[:cap]


def _flag_job_for_admin(
    client: Any,
    *,
    job_id: str,
    customer_id: str,
    category: str,
    service_area: str,
) -> bool:
    existing = (
        client.table("flags")
        .select("id")
        .eq("entity_type", "job")
        .eq("entity_id", job_id)
        .eq("reason", RFQ_NO_MATCH_FLAG_REASON)
        .eq("status", "open")
        .limit(1)
        .execute()
    )
    if _rows(existing):
        return False

    client.table("flags").insert(
        {
            "entity_type": "job",
            "entity_id": job_id,
            "reason": RFQ_NO_MATCH_FLAG_REASON,
            "reporter_user_id": customer_id,
            "status": "open",
        }
    ).execute()
    client.table("audit_log").insert(
        {
            "actor": SYSTEM_REPORTER_ID,
            "action": "rfq.no_match_admin_flag",
            "entity_type": "job",
            "entity_id": job_id,
            "before": None,
            "after": {
                "category": category,
                "service_area": service_area,
                "reason": RFQ_NO_MATCH_FLAG_REASON,
            },
        }
    ).execute()
    return True


def broadcast_job(
    service_client: ServiceRoleClient,
    *,
    job_id: str,
    customer_id: str,
    category: str,
    service_area: str,
    description: str,
) -> BroadcastResult:
    """Notify matched providers via outbox; flag admin when no matches."""
    client = service_client.client
    cap = _read_broadcast_cap(client)
    all_matches = match_providers(
        service_client,
        category=category,
        service_area=service_area,
        exclude_owner_id=customer_id,
    )
    providers = all_matches[:cap]

    if not providers:
        admin_flagged = _flag_job_for_admin(
            client,
            job_id=job_id,
            customer_id=customer_id,
            category=category,
            service_area=service_area,
        )
        return BroadcastResult(
            job_id=job_id,
            matched_count=0,
            notified_count=0,
            capped=False,
            no_match=True,
            admin_flagged=admin_flagged,
            matched_vendor_ids=(),
        )

    label = load_category_tree(client).label(category)
    notified = 0
    for provider in providers:
        payload = {
            "job_id": job_id,
            "vendor_id": provider.vendor_id,
            "service_id": provider.service_id,
            "category": label,
            "service_area": service_area,
            "description_preview": description[:160],
            # The dispatcher resolves the provider's phone/`to` and locale from this
            # canonical key (payload['recipient_id']) before rendering the template.
            "recipient_id": provider.owner_user_id,
        }
        row = enqueue_outbox_row(
            client,
            event_type=RFQ_MATCH_EVENT,
            entity_id=f"{job_id}:{provider.vendor_id}",
            channel="whatsapp",
            template=RFQ_MATCH_TEMPLATE,
            payload=payload,
        )
        if row is not None:
            notified += 1

    return BroadcastResult(
        job_id=job_id,
        matched_count=len(providers),
        notified_count=notified,
        capped=len(all_matches) > cap,
        no_match=False,
        admin_flagged=False,
        matched_vendor_ids=tuple(provider.vendor_id for provider in providers),
    )
