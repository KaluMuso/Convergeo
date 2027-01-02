"""WhatsApp Cloud API channel adapter (official Meta API only — no WAHA)."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any

import httpx
from app.services.notifications.adapters.base import (
    FailureKind,
    OutboxMessage,
    SendResult,
    transport_failure_kind,
    transport_reason,
)
from app.services.notifications.dedupe import dedupe_log_fields
from app.services.notifications.templates.whatsapp import (
    DEFAULT_API_VERSION,
    WHATSAPP_ACCESS_TOKEN_ENV,
    WHATSAPP_API_VERSION_ENV,
    WHATSAPP_PHONE_NUMBER_ID_ENV,
    WHATSAPP_TOKEN_ENV,
    TemplateRenderError,
    build_cloud_api_template,
    render_whatsapp_template,
)
from app.services.notifications.whatsapp_guard import (
    mask_recipient,
    whatsapp_recipient_allowed,
    whatsapp_send_enabled,
)
from app.services.whatsapp.identity import phone_digits
from app.services.whatsapp.reply import SESSION_TEMPLATE

logger = logging.getLogger(__name__)

GRAPH_API_BASE = "https://graph.facebook.com"

# Meta error subcodes mapped to permanent delivery failures.
_PERMANENT_ERROR_CODES: frozenset[int] = frozenset(
    {
        131026,  # recipient not on WhatsApp / blocked
        131047,  # re-engagement message not allowed
        132000,  # template param count mismatch
        132001,  # template does not exist / not approved
        132005,  # template hydration failed (bad params)
        132007,  # template format mismatch
        132012,  # template parameter invalid
        132015,  # template paused / disabled
        133010,  # phone number not registered
        100,  # invalid parameter (when paired with template errors)
    }
)

_RETRYABLE_HTTP_STATUS: frozenset[int] = frozenset({425, 429, 503})
#: Gateway/server errors can arrive after Meta already accepted the message, so a resend could
#: reach the customer twice: park for reconciliation instead of retrying.
_UNCERTAIN_HTTP_STATUS: frozenset[int] = frozenset({408, 500, 502, 504})


def _resolve_access_token(token_env: str) -> str:
    token = os.environ.get(token_env, "").strip()
    if not token and token_env == WHATSAPP_TOKEN_ENV:
        token = os.environ.get(WHATSAPP_ACCESS_TOKEN_ENV, "").strip()
    if not token:
        msg = f"{token_env} is not configured"
        raise TemplateRenderError(msg)
    return token


def _resolve_phone_number_id(phone_env: str) -> str:
    phone_number_id = os.environ.get(phone_env, "").strip()
    if not phone_number_id:
        msg = f"{phone_env} is not configured"
        raise TemplateRenderError(msg)
    return phone_number_id


def _resolve_api_version() -> str:
    raw = os.environ.get(WHATSAPP_API_VERSION_ENV, DEFAULT_API_VERSION)
    return raw.strip() or DEFAULT_API_VERSION


def whatsapp_configured() -> bool:
    """True when the Cloud API credentials are present (token + phone number id).

    Env-only check, no network. Used to route WhatsApp-first digests to email while
    WhatsApp is not live, instead of letting every row fail permanently.
    """
    token = (
        os.environ.get(WHATSAPP_TOKEN_ENV, "").strip()
        or os.environ.get(WHATSAPP_ACCESS_TOKEN_ENV, "").strip()
    )
    phone_number_id = os.environ.get(WHATSAPP_PHONE_NUMBER_ID_ENV, "").strip()
    # The master switch (default off) keeps credentials from putting real users on WhatsApp.
    return bool(token and phone_number_id and whatsapp_send_enabled())


def _error_reason(http_status: int, error_subcode: int | None, error_code: int | None) -> str:
    code = error_subcode if error_subcode is not None else error_code
    suffix = f"_code_{code}" if isinstance(code, int) else ""
    return f"whatsapp_http_{http_status}{suffix}"


def classify_whatsapp_error(
    *,
    http_status: int | None,
    error_code: int | None,
    error_subcode: int | None,
    error_message: str | None,
) -> FailureKind:
    """Map Cloud API errors to retryable vs permanent vs uncertain failure taxonomy."""
    if http_status is not None and http_status in _UNCERTAIN_HTTP_STATUS:
        return FailureKind.UNCERTAIN
    if http_status is not None and http_status in _RETRYABLE_HTTP_STATUS:
        return FailureKind.RETRYABLE

    code = error_subcode if error_subcode is not None else error_code
    if code is not None and code in _PERMANENT_ERROR_CODES:
        return FailureKind.PERMANENT

    lowered = (error_message or "").lower()
    if any(
        phrase in lowered
        for phrase in (
            "rate limit",
            "too many requests",
            "temporarily unavailable",
            "service unavailable",
            "internal error",
        )
    ):
        return FailureKind.RETRYABLE

    if any(
        phrase in lowered
        for phrase in (
            "template",
            "not a valid whatsapp user",
            "blocked",
            "opted out",
            "invalid phone",
            "parameter",
        )
    ):
        return FailureKind.PERMANENT

    if http_status is not None and 400 <= http_status < 500:
        return FailureKind.PERMANENT

    if http_status is not None and http_status >= 500:
        return FailureKind.RETRYABLE

    return FailureKind.RETRYABLE


def _response_json(response: httpx.Response) -> Any:
    """The reply body as JSON, or None when it is empty or not JSON (an HTML 503, say)."""
    try:
        return response.json()
    except ValueError:
        return None


def _extract_error_fields(body: Any) -> tuple[int | None, int | None, str | None]:
    if not isinstance(body, dict):
        return None, None, None
    error = body.get("error")
    if not isinstance(error, dict):
        return None, None, None
    code = error.get("code")
    subcode = error.get("error_subcode")
    message = error.get("message")
    parsed_code = int(code) if isinstance(code, int) else None
    parsed_subcode = int(subcode) if isinstance(subcode, int) else None
    parsed_message = str(message) if message is not None else None
    return parsed_code, parsed_subcode, parsed_message


def _extract_message_id(response: httpx.Response) -> str | None:
    """Pull the ``wamid`` from a Cloud API send response (``messages[0].id``)."""
    try:
        body = response.json()
    except ValueError:
        return None
    if not isinstance(body, dict):
        return None
    messages = body.get("messages")
    if isinstance(messages, list) and messages and isinstance(messages[0], dict):
        value = messages[0].get("id")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


@dataclass
class WhatsAppAdapter:
    """Send outbox messages via the official WhatsApp Cloud API."""

    client: httpx.AsyncClient | None = None
    phone_number_id: str | None = None
    access_token: str | None = None
    api_version: str | None = None

    async def _send_session_text(self, message: OutboxMessage) -> SendResult:
        """Free-text reply inside the customer's open window. Not a template."""
        payload = message.payload if isinstance(message.payload, dict) else {}
        to_raw = payload.get("to")
        body = payload.get("body")
        if not isinstance(to_raw, str) or not isinstance(body, str) or not body.strip():
            return SendResult(
                success=False,
                failure_kind=FailureKind.PERMANENT,
                message="session reply is missing a recipient or body",
                reason="whatsapp_recipient_or_body_missing",
            )
        if not whatsapp_recipient_allowed(to_raw):
            logger.info(
                "WhatsApp session reply blocked by production guard",
                extra={**dedupe_log_fields(message.dedupe_key), "to": mask_recipient(to_raw)},
            )
            return SendResult(
                success=False,
                failure_kind=FailureKind.PERMANENT,
                message="whatsapp_blocked_by_guard",
                reason="whatsapp_blocked_by_guard",
            )
        digits = phone_digits(to_raw)
        api_body = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": digits,
            "type": "text",
            "text": {"preview_url": False, "body": body.strip()[:4096]},
        }
        try:
            phone_number_id = self.phone_number_id or _resolve_phone_number_id(
                WHATSAPP_PHONE_NUMBER_ID_ENV
            )
            access_token = self.access_token or _resolve_access_token(WHATSAPP_TOKEN_ENV)
            api_version = self.api_version or _resolve_api_version()
        except TemplateRenderError as exc:
            return SendResult(
                success=False,
                failure_kind=FailureKind.PERMANENT,
                message=str(exc),
                reason="whatsapp_template_or_config_error",
            )
        url = f"{GRAPH_API_BASE}/{api_version}/{phone_number_id}/messages"
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }
        owns_client = self.client is None
        http = self.client or httpx.AsyncClient(timeout=15.0)
        try:
            response = await http.post(url, json=api_body, headers=headers)
            if response.is_success:
                return SendResult(success=True, provider_message_id=_extract_message_id(response))
            error_code, error_subcode, error_message = _extract_error_fields(
                _response_json(response)
            )
            failure_kind = classify_whatsapp_error(
                http_status=response.status_code,
                error_code=error_code,
                error_subcode=error_subcode,
                error_message=error_message,
            )
            return SendResult(
                success=False,
                failure_kind=failure_kind,
                message=error_message or response.text,
                reason=_error_reason(response.status_code, error_subcode, error_code),
            )
        except httpx.HTTPError as exc:
            return SendResult(
                success=False,
                failure_kind=transport_failure_kind(exc),
                message=str(exc),
                reason=transport_reason(exc),
            )
        finally:
            if owns_client:
                await http.aclose()

    async def send(self, message: OutboxMessage) -> SendResult:
        if message.channel != "whatsapp":
            return SendResult(
                success=False,
                failure_kind=FailureKind.PERMANENT,
                message="WhatsAppAdapter only handles whatsapp channel",
                reason="whatsapp_wrong_channel",
            )
        if message.template == SESSION_TEMPLATE:
            return await self._send_session_text(message)
        if not message.template:
            return SendResult(
                success=False,
                failure_kind=FailureKind.PERMANENT,
                message="missing template on outbox message",
                reason="whatsapp_template_missing",
            )

        try:
            rendered = render_whatsapp_template(message.template, message.payload)
            if not whatsapp_recipient_allowed(rendered.to_e164):
                # Fail closed: master switch off or number not allowlisted. Permanent so
                # the existing fallback delivers by SMS/email instead.
                logger.info(
                    "WhatsApp send blocked by production guard",
                    extra={
                        "template": message.template,
                        **dedupe_log_fields(message.dedupe_key),
                        "to": mask_recipient(rendered.to_e164),
                        "enabled": whatsapp_send_enabled(),
                    },
                )
                return SendResult(
                    success=False,
                    failure_kind=FailureKind.PERMANENT,
                    message="whatsapp_blocked_by_guard",
                    reason="whatsapp_blocked_by_guard",
                )
            api_body = build_cloud_api_template(rendered)
            phone_number_id = self.phone_number_id or _resolve_phone_number_id(
                rendered.phone_number_id_env
            )
            access_token = self.access_token or _resolve_access_token(rendered.token_env)
            api_version = self.api_version or _resolve_api_version()
        except TemplateRenderError as exc:
            return SendResult(
                success=False,
                failure_kind=FailureKind.PERMANENT,
                message=str(exc),
                reason="whatsapp_template_or_config_error",
            )

        url = f"{GRAPH_API_BASE}/{api_version}/{phone_number_id}/messages"
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }

        owns_client = self.client is None
        http = self.client or httpx.AsyncClient(timeout=15.0)
        try:
            response = await http.post(url, json=api_body, headers=headers)
            if response.is_success:
                logger.info(
                    "WhatsApp template sent",
                    extra={
                        "template": message.template,
                        **dedupe_log_fields(message.dedupe_key),
                    },
                )
                return SendResult(
                    success=True,
                    provider_message_id=_extract_message_id(response),
                )

            error_code, error_subcode, error_message = _extract_error_fields(
                _response_json(response)
            )
            failure_kind = classify_whatsapp_error(
                http_status=response.status_code,
                error_code=error_code,
                error_subcode=error_subcode,
                error_message=error_message,
            )
            detail = error_message or response.text
            logger.warning(
                "WhatsApp send failed",
                extra={
                    "template": message.template,
                    **dedupe_log_fields(message.dedupe_key),
                    "http_status": response.status_code,
                    "error_code": error_code,
                    "error_subcode": error_subcode,
                    "failure_kind": failure_kind,
                },
            )
            return SendResult(
                success=False,
                failure_kind=failure_kind,
                message=detail,
                reason=_error_reason(response.status_code, error_subcode, error_code),
            )
        except httpx.HTTPError as exc:
            logger.warning(
                "WhatsApp transport error",
                extra={"template": message.template, **dedupe_log_fields(message.dedupe_key)},
            )
            return SendResult(
                success=False,
                failure_kind=transport_failure_kind(exc),
                message=str(exc),
                reason=transport_reason(exc),
            )
        finally:
            if owns_client:
                await http.aclose()
