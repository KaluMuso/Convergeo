"""M17 customer clips — guarded lifecycle via ``transition_customer_clip``."""

from __future__ import annotations

from typing import Any, Final, Protocol

from app.errors import AppError

DRAFT: Final = "draft"
SCREENING: Final = "screening"
PENDING: Final = "pending"
PUBLISHED: Final = "published"
REJECTED: Final = "rejected"
TAKEN_DOWN: Final = "taken_down"

PUBLIC_STATUS: Final = PUBLISHED

ALLOWED_TRANSITIONS: Final[dict[str, frozenset[str]]] = {
    DRAFT: frozenset({SCREENING}),
    SCREENING: frozenset({PENDING, REJECTED}),
    PENDING: frozenset({PUBLISHED, REJECTED}),
    PUBLISHED: frozenset({TAKEN_DOWN}),
    REJECTED: frozenset(),
    TAKEN_DOWN: frozenset(),
}


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


def _rpc_transition(
    service_client: ServiceRoleClient,
    *,
    clip_id: str,
    to_status: str,
    actor_id: str,
    reason: str | None = None,
) -> str:
    try:
        response = service_client.client.rpc(
            "transition_customer_clip",
            {
                "p_clip_id": clip_id,
                "p_to": to_status,
                "p_actor": actor_id,
                "p_reason": reason,
            },
        ).execute()
    except Exception as exc:
        message = str(exc).lower()
        if "customer_clip_transition_conflict" in message or "55000" in message:
            raise AppError(
                code="customer_clip_transition_conflict",
                message="Clip status changed concurrently",
                http_status=409,
            ) from exc
        if "customer_clip_invalid_transition" in message:
            raise AppError(
                code="customer_clip_invalid_transition",
                message="Invalid clip status transition",
                http_status=409,
            ) from exc
        if "customer_clip_media_not_ready" in message:
            raise AppError(
                code="customer_clip_media_not_ready",
                message="Clip media is not ready",
                http_status=422,
            ) from exc
        if "customer_clip_reason_required" in message:
            raise AppError(
                code="customer_clip_reason_required",
                message="A reason is required",
                http_status=422,
            ) from exc
        raise

    data = getattr(response, "data", None)
    if isinstance(data, str):
        return data
    if isinstance(data, list) and data and isinstance(data[0], str):
        return data[0]
    return to_status


def start_screening(service_client: ServiceRoleClient, *, clip_id: str, actor_id: str) -> str:
    return _rpc_transition(service_client, clip_id=clip_id, to_status=SCREENING, actor_id=actor_id)


def pass_screening(service_client: ServiceRoleClient, *, clip_id: str, actor_id: str) -> str:
    return _rpc_transition(service_client, clip_id=clip_id, to_status=PENDING, actor_id=actor_id)


def reject(
    service_client: ServiceRoleClient,
    *,
    clip_id: str,
    reason: str,
    actor_id: str,
) -> str:
    return _rpc_transition(
        service_client, clip_id=clip_id, to_status=REJECTED, actor_id=actor_id, reason=reason
    )


def publish(service_client: ServiceRoleClient, *, clip_id: str, actor_id: str) -> str:
    return _rpc_transition(service_client, clip_id=clip_id, to_status=PUBLISHED, actor_id=actor_id)


def take_down(
    service_client: ServiceRoleClient,
    *,
    clip_id: str,
    reason: str,
    actor_id: str,
) -> str:
    return _rpc_transition(
        service_client, clip_id=clip_id, to_status=TAKEN_DOWN, actor_id=actor_id, reason=reason
    )