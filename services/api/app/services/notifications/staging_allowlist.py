"""Staging-only recipient allowlist for outbound notifications.

``STAGING_ALLOW_OUTBOUND=true`` lets staging send real WhatsApp/SMS/email. Without a
guard that would also message every number in staging data, so on staging each adapter
is wrapped: a send only goes out when the recipient is listed in
``STAGING_OUTBOUND_ALLOWLIST`` (comma-separated phone numbers and/or email addresses).
An empty or missing list blocks everything (fail closed). Production is never wrapped.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass

from app.services.notifications.adapters.base import (
    ChannelAdapter,
    FailureKind,
    OutboxMessage,
    SendResult,
)
from app.services.notifications.dedupe import dedupe_log_fields

logger = logging.getLogger(__name__)

ALLOWLIST_ENV = "STAGING_OUTBOUND_ALLOWLIST"


def _normalize(value: str) -> str:
    raw = value.strip().lower()
    if "@" in raw:
        return raw
    digits = re.sub(r"\D", "", raw)
    # 0XXXXXXXXX (local) and 260XXXXXXXXX (international) compare equal.
    if digits.startswith("0") and len(digits) == 10:
        digits = "260" + digits[1:]
    return digits


def load_allowlist() -> frozenset[str]:
    entries = os.environ.get(ALLOWLIST_ENV, "").split(",")
    return frozenset(n for n in (_normalize(e) for e in entries) if n)


def _recipients(message: OutboxMessage) -> list[str]:
    payload = message.payload
    keys = ("email", "to") if message.channel == "email" else ("to", "phone", "phone_e164")
    return [str(payload[k]) for k in keys if payload.get(k)]


@dataclass(frozen=True)
class AllowlistAdapter:
    """Wraps a channel adapter; sends only to allowlisted recipients."""

    inner: ChannelAdapter
    allowed: frozenset[str]

    async def send(self, message: OutboxMessage) -> SendResult:
        recipients = [_normalize(r) for r in _recipients(message)]
        if not recipients or any(r not in self.allowed for r in recipients):
            # Log only the last 3 characters of the recipient, never the full contact.
            logger.warning(
                "staging allowlist blocked send",
                extra={
                    "channel": message.channel,
                    **dedupe_log_fields(message.dedupe_key),
                    "recipient_tail": (recipients[0][-3:] if recipients else ""),
                },
            )
            return SendResult(
                success=False,
                failure_kind=FailureKind.PERMANENT,
                message="staging allowlist: recipient not allowed",
            )
        return await self.inner.send(message)


def wrap_with_allowlist(adapters: dict[str, ChannelAdapter]) -> dict[str, ChannelAdapter]:
    allowed = load_allowlist()
    return {name: AllowlistAdapter(a, allowed) for name, a in adapters.items()}
