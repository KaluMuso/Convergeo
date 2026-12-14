"""Build the live channel-adapter map, defensively.

WhatsApp is always constructed (its adapter resolves env lazily at send-time and
never raises on construction). SMS/email builders read required env eagerly and
raise when unconfigured; in pre-credential environments those channels get an
``UnconfiguredAdapter`` that fails every send (never a silent "success"), so a row
is retried or falls back to email.

Staging (``ENV=staging``) forces noop adapters unless ``STAGING_ALLOW_OUTBOUND``
is explicitly truthy — production WhatsApp/SMS/email must not fire from staging.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

from app.core.env_guards import outbound_suppressed
from app.services.notifications.adapters.base import (
    ChannelAdapter,
    FailureKind,
    NoopAdapter,
    OutboxMessage,
    SendResult,
)
from app.services.notifications.adapters.email import build_email_adapter
from app.services.notifications.adapters.sms import build_sms_adapter
from app.services.notifications.adapters.whatsapp import WhatsAppAdapter
from app.services.notifications.staging_allowlist import wrap_with_allowlist

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class UnconfiguredAdapter:
    """Stands in for a channel with no credentials. It FAILS every send.

    A noop that reports success would mark the row ``sent`` and silently drop the
    notification (and skip the fallback to email). Failing keeps the row visible and,
    for SMS/WhatsApp, lets the dispatcher fall back to the next channel.
    """

    channel: str
    retryable: bool = False

    async def send(self, message: OutboxMessage) -> SendResult:
        return SendResult(
            success=False,
            failure_kind=FailureKind.RETRYABLE if self.retryable else FailureKind.PERMANENT,
            message=f"{self.channel} adapter not configured",
        )


def build_adapters() -> dict[str, ChannelAdapter]:
    """Return the whatsapp/sms/email adapter map, noop-falling-back on missing env."""
    if outbound_suppressed():
        logger.info(
            "ENV=staging: outbound notifications suppressed "
            "(set STAGING_ALLOW_OUTBOUND=true to enable staging-only channels)"
        )
        noop = NoopAdapter()
        return {"whatsapp": noop, "sms": noop, "email": noop}

    adapters: dict[str, ChannelAdapter] = {"whatsapp": WhatsAppAdapter()}

    try:
        adapters["sms"] = build_sms_adapter()
    except Exception:
        logger.warning("SMS adapter not configured; sends will fail over to email")
        adapters["sms"] = UnconfiguredAdapter("sms")

    try:
        adapters["email"] = build_email_adapter()
    except Exception:
        logger.error("Email adapter not configured (RESEND_API_KEY); email sends will retry")
        adapters["email"] = UnconfiguredAdapter("email", retryable=True)

    if os.environ.get("ENV", "").strip().lower() == "staging":
        # Outbound is on for staging: only allowlisted recipients may receive anything.
        return wrap_with_allowlist(adapters)
    return adapters
