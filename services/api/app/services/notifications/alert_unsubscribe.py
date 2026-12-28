"""Price-drop / back-in-stock alert emails: the off switch and the unsubscribe token.

``LISTING_ALERT_EMAILS`` must be exactly ``true`` AND ``ALERT_UNSUBSCRIBE_SECRET`` must be a
real secret before any alert email goes out: no alert may leave without a working
unsubscribe link.

The token names one alert and is signed with HMAC-SHA256. It needs no sign-in and never
expires (an old email must still unsubscribe), and all it can do is switch that alert off.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import re
from uuid import UUID

from app.core.site_url import public_api_url, public_site_url

logger = logging.getLogger(__name__)

ALERT_EMAILS_ENV = "LISTING_ALERT_EMAILS"
UNSUBSCRIBE_SECRET_ENV = "ALERT_UNSUBSCRIBE_SECRET"
MIN_SECRET_LENGTH = 32
ALERT_TEMPLATES: frozenset[str] = frozenset({"price_drop_alert", "back_in_stock_alert"})

# Signed text is prefixed so the same key can never vouch for another kind of token.
_PURPOSE = b"listing-alert-unsubscribe:v1:"
# 16 id bytes + 32 signature bytes = 64 base64url characters, no padding.
_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{64}")


def _secret() -> bytes | None:
    """The signing key, or ``None`` when it is missing or too short to be a real secret."""
    value = os.environ.get(UNSUBSCRIBE_SECRET_ENV, "").strip()
    return value.encode("utf-8") if len(value) >= MIN_SECRET_LENGTH else None


def alert_emails_enabled() -> bool:
    """Default OFF. On only with the exact string ``true`` and a usable secret."""
    if os.environ.get(ALERT_EMAILS_ENV, "").strip().lower() != "true":
        return False
    if _secret() is None:
        logger.error("Alert emails are switched on but the unsubscribe secret is missing or short")
        return False
    return True


def is_alert_email(template: str | None) -> bool:
    """True when this template goes out as an alert email right now."""
    return template in ALERT_TEMPLATES and alert_emails_enabled()


def _sign(alert_id: UUID, key: bytes) -> bytes:
    return hmac.new(key, _PURPOSE + alert_id.bytes, hashlib.sha256).digest()


def make_unsubscribe_token(alert_id: str) -> str:
    key = _secret()
    if key is None:
        raise RuntimeError(f"{UNSUBSCRIBE_SECRET_ENV} is required to sign unsubscribe links")
    parsed = UUID(alert_id)
    return base64.urlsafe_b64encode(parsed.bytes + _sign(parsed, key)).decode("ascii")


def read_unsubscribe_token(token: str) -> str | None:
    """The alert id the token was signed for, or ``None`` for anything else."""
    key = _secret()
    if key is None or not _TOKEN_RE.fullmatch(token):
        return None
    raw = base64.urlsafe_b64decode(token)
    alert_id = UUID(bytes=raw[:16])
    return str(alert_id) if hmac.compare_digest(raw[16:], _sign(alert_id, key)) else None


def unsubscribe_page_url(token: str) -> str:
    """Customer page with the one button (link in the email body)."""
    return f"{public_site_url()}/en/alerts/unsubscribe?token={token}"


def one_click_unsubscribe_url(token: str) -> str:
    """API address that mail providers POST to (RFC 8058 ``List-Unsubscribe``)."""
    return f"{public_api_url()}/alerts/unsubscribe?token={token}"
