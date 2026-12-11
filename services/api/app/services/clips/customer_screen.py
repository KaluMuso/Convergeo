"""M17 customer clips — caption screen before upload slot (<=150 chars)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Protocol

from app.services.clips import customer_state_machine
from app.services.clips.customer_eligibility import CAPTION_MAX_LEN
from app.services.moderation.prohibited import screen_listing

logger = logging.getLogger(__name__)


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


@dataclass(frozen=True, slots=True)
class ScreenVerdict:
    allowed: bool
    reason: str | None = None
    matched: str | None = None

    @property
    def rejection_reason(self) -> str:
        if self.allowed:
            return ""
        return f"prohibited_{self.reason or 'content'}"


def screen_text(caption: str | None) -> ScreenVerdict:
    if caption is not None and len(caption) > CAPTION_MAX_LEN:
        return ScreenVerdict(allowed=False, reason="caption_too_long")
    guard = screen_listing(title=caption, description=None, category=None)
    if guard.allowed:
        return ScreenVerdict(allowed=True)
    return ScreenVerdict(allowed=False, reason=guard.reason, matched=guard.matched)


def apply_screen(
    service_client: ServiceRoleClient,
    *,
    clip_id: str,
    caption: str | None,
    actor_id: str,
) -> ScreenVerdict:
    verdict = screen_text(caption)
    if verdict.allowed:
        customer_state_machine.pass_screening(
            service_client, clip_id=clip_id, actor_id=actor_id
        )
        return verdict
    logger.info(
        "customer clip rejected by automated screen",
        extra={"clip_id": clip_id, "reason": verdict.reason},
    )
    customer_state_machine.reject(
        service_client,
        clip_id=clip_id,
        reason=verdict.rejection_reason,
        actor_id=actor_id,
    )
    return verdict