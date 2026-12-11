"""Look up auth.users identity fields via the service-role admin API.

``profiles`` carries ``phone`` and ``display_name`` but deliberately NOT
``email`` — the customer email lives only in ``auth.users``, which PostgREST
does not expose. The service-role client's gotrue admin API is the supported
server-side read path (already used for account deletion in the privacy flow).

Reused by any surface that needs the email we never copied into ``profiles``:
the Lenco card widget (which requires a customer email) and the email tertiary
notification channel.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any, Protocol

logger = logging.getLogger(__name__)


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


def lookup_confirmed_email(service_client: ServiceRoleClient, *, user_id: str) -> str | None:
    """Return ``auth.users`` email only when ``email_confirmed_at`` is set."""
    if not user_id:
        return None
    try:
        response = service_client.client.auth.admin.get_user_by_id(user_id)
    except Exception:
        logger.exception("auth.users confirmed-email lookup failed for user %s", user_id)
        return None
    user = getattr(response, "user", None)
    if getattr(user, "email_confirmed_at", None) is None:
        return None
    email = getattr(user, "email", None)
    if isinstance(email, str) and email.strip():
        return email.strip()
    return None


def lookup_user_email(service_client: ServiceRoleClient, *, user_id: str) -> str | None:
    """Return the user's ``auth.users`` email, or ``None`` if absent/unavailable.

    Never raises: a gotrue error (network, missing user) is logged and returns
    ``None`` so callers apply their own "email required" handling rather than
    surfacing a 500. The value is stripped; empty/whitespace becomes ``None``.
    """
    if not user_id:
        return None
    try:
        response = service_client.client.auth.admin.get_user_by_id(user_id)
    except Exception:
        logger.exception("auth.users email lookup failed for user %s", user_id)
        return None
    user = getattr(response, "user", None)
    email = getattr(user, "email", None)
    if isinstance(email, str) and email.strip():
        return email.strip()
    return None


class AuthLookupError(RuntimeError):
    """Supabase Auth could not be reached: the phone's state is unknown, not unverified."""


def lookup_confirmed_phone_strict(service_client: ServiceRoleClient, *, user_id: str) -> str | None:
    """Like ``lookup_confirmed_phone`` but a gotrue failure raises ``AuthLookupError``.

    ``None`` still means the user has no SMS-confirmed phone. Use this where an outage
    must be retried later rather than treated as "unverified" (e.g. refund payouts).
    """
    if not user_id:
        return None
    try:
        response = service_client.client.auth.admin.get_user_by_id(user_id)
    except Exception as exc:
        logger.exception("auth.users confirmed-phone lookup failed for user %s", user_id)
        raise AuthLookupError("auth lookup failed") from exc
    user = getattr(response, "user", None)
    if getattr(user, "phone_confirmed_at", None) is None:
        return None
    phone = getattr(user, "phone", None)
    if isinstance(phone, str) and phone.strip():
        return phone.strip()
    return None


def lookup_user_created_at(service_client: ServiceRoleClient, *, user_id: str) -> datetime | None:
    """Return ``auth.users.created_at`` when available."""
    if not user_id:
        return None
    try:
        response = service_client.client.auth.admin.get_user_by_id(user_id)
    except Exception:
        logger.exception("auth.users created_at lookup failed for user %s", user_id)
        return None
    user = getattr(response, "user", None)
    created = getattr(user, "created_at", None)
    if isinstance(created, datetime):
        return created if created.tzinfo else created.replace(tzinfo=UTC)
    if isinstance(created, str):
        try:
            parsed = datetime.fromisoformat(created.replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None


def lookup_confirmed_phone(service_client: ServiceRoleClient, *, user_id: str) -> str | None:
    """Return the ``auth.users`` phone only when ``phone_confirmed_at`` is set.

    The phone is confirmed by Supabase Auth after an SMS OTP (phone sign-in or an
    OTP-verified phone change). Never raises: a gotrue error is logged and returns
    ``None`` so the caller treats the phone as unverified.
    """
    if not user_id:
        return None
    try:
        response = service_client.client.auth.admin.get_user_by_id(user_id)
    except Exception:
        logger.exception("auth.users confirmed-phone lookup failed for user %s", user_id)
        return None
    user = getattr(response, "user", None)
    if getattr(user, "phone_confirmed_at", None) is None:
        return None
    phone = getattr(user, "phone", None)
    if isinstance(phone, str) and phone.strip():
        return phone.strip()
    return None
