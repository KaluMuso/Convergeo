"""M17 customer clips — server-side eligibility (fail closed, distinct i18n keys)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Final, Protocol

from app.services.clips import flags
from app.services.identity import lookup_confirmed_phone, lookup_user_created_at

CONSENTS_TABLE: Final = "customer_clip_consents"
CURRENT_GUIDELINES_VERSION: Final = "1"
ACCOUNT_MIN_AGE: Final = timedelta(days=7)
CAPTION_MAX_LEN: Final = 150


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


def _consent_row(service_client: ServiceRoleClient, user_id: str) -> dict[str, Any] | None:
    rows = _rows(
        service_client.client.table(CONSENTS_TABLE)
        .select("*")
        .eq("user_id", user_id)
        .maybe_single()
        .execute()
    )
    return rows[0] if rows else None


def eligibility_blockers(
    service_client: ServiceRoleClient,
    *,
    user_id: str,
    now: datetime | None = None,
) -> list[str]:
    """Return machine codes for each failed gate (empty list means eligible)."""
    reference = now or datetime.now(UTC)
    blockers: list[str] = []

    if not flags.clips_enabled(service_client):
        blockers.append("clips_disabled")
    elif not flags.clips_customer_flag_enabled(service_client):
        blockers.append("clips_customer_disabled")

    if lookup_confirmed_phone(service_client, user_id=user_id) is None:
        blockers.append("phone_unverified")

    created = lookup_user_created_at(service_client, user_id=user_id)
    if created is None:
        blockers.append("account_age_unknown")
    elif reference - created < ACCOUNT_MIN_AGE:
        blockers.append("account_too_new")

    consent = _consent_row(service_client, user_id)
    if consent is None:
        blockers.append("consent_missing")
    else:
        if not consent.get("adult_confirmed_at") or not consent.get("accepted_at"):
            blockers.append("consent_incomplete")
        elif str(consent.get("guidelines_version") or "") != CURRENT_GUIDELINES_VERSION:
            blockers.append("guidelines_stale")
        suspended_until = consent.get("clips_suspended_until")
        if suspended_until:
            try:
                stamp = datetime.fromisoformat(str(suspended_until).replace("Z", "+00:00"))
                if stamp.tzinfo is None:
                    stamp = stamp.replace(tzinfo=UTC)
                if stamp > reference:
                    blockers.append("clips_suspended")
            except ValueError:
                blockers.append("clips_suspended")

    return blockers


def assert_eligible(service_client: ServiceRoleClient, *, user_id: str) -> None:
    from app.errors import AppError

    blockers = eligibility_blockers(service_client, user_id=user_id)
    if not blockers:
        return
    primary = blockers[0]
    raise AppError(
        code="customer_clip_ineligible",
        message="Not eligible to upload customer clips",
        http_status=403,
        details={"reasons": blockers, "i18n_key": f"customerClips.eligibility.{primary}"},
    )


def media_problems(clip: dict[str, Any]) -> list[str]:
    """Pre-publish validation mirroring ``transition_customer_clip`` publish checks."""
    problems: list[str] = []
    if not clip.get("poster_url"):
        problems.append("poster_missing")
    duration = clip.get("duration_s")
    if not isinstance(duration, int) or duration <= 0 or duration > 30:
        problems.append("duration_invalid")
    renditions = clip.get("renditions")
    if not isinstance(renditions, dict) or "480p" not in renditions:
        problems.append("rendition_480p_missing")
    return problems