from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

import httpx
from app.services.notifications.dedupe import dedupe_log_fields

logger = logging.getLogger(__name__)


class FailureKind(StrEnum):
    RETRYABLE = "retryable"
    PERMANENT = "permanent"
    #: The provider may have accepted the message (timeout or dropped connection after the
    #: request was sent). Never retried and never falls back: the row is parked for review.
    UNCERTAIN = "uncertain"


#: Errors raised before any request bytes reached the provider, so a retry cannot duplicate.
_NOT_SENT_ERRORS: tuple[type[Exception], ...] = (
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.PoolTimeout,
)


def transport_reason(exc: Exception) -> str:
    """The error class only: an exception's text can echo headers or the request."""
    return f"transport_{type(exc).__name__}"


def transport_failure_kind(exc: Exception) -> FailureKind:
    """RETRYABLE only when the request provably never left; anything else is UNCERTAIN."""
    if isinstance(exc, _NOT_SENT_ERRORS):
        return FailureKind.RETRYABLE
    return FailureKind.UNCERTAIN


@dataclass(frozen=True, slots=True)
class OutboxMessage:
    id: str
    dedupe_key: str
    channel: str
    template: str | None
    payload: dict[str, Any]


@dataclass(frozen=True, slots=True)
class SendResult:
    success: bool
    failure_kind: FailureKind | None = None
    message: str | None = None
    provider_message_id: str | None = None
    #: Short fixed code for why a send failed, safe to store. Never provider text.
    reason: str | None = None


@runtime_checkable
class ChannelAdapter(Protocol):
    async def send(self, message: OutboxMessage) -> SendResult:
        """Deliver an outbox message on this channel."""


@dataclass
class NoopAdapter:
    """Test adapter that records sends and supports scripted failures."""

    sent: list[OutboxMessage] = field(default_factory=list)
    _sent_dedupe_keys: set[str] = field(default_factory=set)
    failures: dict[str, SendResult] = field(default_factory=dict)

    async def send(self, message: OutboxMessage) -> SendResult:
        scripted = self.failures.get(message.dedupe_key)
        if scripted is not None:
            if scripted.success:
                self._record(message)
            return scripted

        if message.dedupe_key in self._sent_dedupe_keys:
            return SendResult(success=True, message="already_sent")

        self._record(message)
        logger.info(
            "NoopAdapter sent notification",
            extra={**dedupe_log_fields(message.dedupe_key), "channel": message.channel},
        )
        return SendResult(success=True)

    def _record(self, message: OutboxMessage) -> None:
        self._sent_dedupe_keys.add(message.dedupe_key)
        self.sent.append(message)
