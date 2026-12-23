"""Pickup PIN handling for notifications: the outbox stores a reference, never the PIN.

The PIN is deterministic for an (order, token version) pair (see ``derive_pin``), so the
outbox payload carries only ``pickup_pin_ref = {"order_id", "version"}``. The dispatcher
resolves it in memory immediately before the adapter send; the resolved PIN is never
written back to ``notification_outbox`` (not on retry, suppression or channel fallback).
"""

from __future__ import annotations

import logging
from typing import Any

from app.logging import error_fields
from app.services.pickup.tokens import derive_pin, verify_pin

logger = logging.getLogger(__name__)

PIN_REF_KEY = "pickup_pin_ref"
# Keys that must never be persisted in the outbox.
FORBIDDEN_PERSISTED_KEYS: tuple[str, ...] = ("pickup_pin", "pickup_qr_token")
# Stored in place of "PIN 123456" so the template slot is non-empty but not secret.
PIN_PLACEHOLDER_DETAILS = "Your pickup PIN is in your Convergeo order page."


class PinResolveTransientError(Exception):
    """A temporary failure (DB/network) resolving the PIN; the row must stay retryable."""


def build_pin_ref(*, order_id: str, version: int) -> dict[str, Any]:
    return {"order_id": order_id, "version": int(version)}


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return [data]
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    return []


def resolve_pickup_secrets(client: Any, payload: dict[str, Any]) -> dict[str, Any] | None:
    """Return a send-time copy of ``payload`` with the PIN filled in.

    * No ``pickup_pin_ref`` → payload returned unchanged.
    * Ref valid and still current → copy with ``pickup_pin`` and ``pickup_details`` set.
    * Ref stale (token re-issued), order no longer ``ready``, or malformed
      → ``None``: the caller must NOT send (a wrong PIN is worse than none).
    * Transient lookup failure → raises ``PinResolveTransientError`` so the caller keeps
      the row pending and retries instead of dropping the notification.
    The input payload is never mutated, so the caller can keep persisting the ref form.
    """
    ref = payload.get(PIN_REF_KEY)
    if ref is None:
        return payload
    if not isinstance(ref, dict):
        return None
    order_id = ref.get("order_id")
    version = ref.get("version")
    if not isinstance(order_id, str) or not isinstance(version, int) or version < 1:
        return None
    try:
        response = (
            client.table("orders")
            .select("status, pickup_pin_hash, pickup_token_version")
            .eq("id", order_id)
            .maybe_single()
            .execute()
        )
        rows = _rows(response)
        if not rows:
            return None
        row = rows[0]
        pin_hash = row.get("pickup_pin_hash")
        if (
            row.get("status") != "ready"
            or int(row.get("pickup_token_version") or 0) != version
            or not isinstance(pin_hash, str)
            or not pin_hash
        ):
            return None
        pin = derive_pin(order_id=order_id, version=version)
        if not verify_pin(pin=pin, order_id=order_id, pin_hash=pin_hash):
            return None
    except Exception as exc:
        logger.warning("pickup pin resolve failed", extra={**error_fields(), "order_id": order_id})
        raise PinResolveTransientError(str(exc)) from exc

    resolved = {k: v for k, v in payload.items() if k != PIN_REF_KEY}
    resolved["pickup_pin"] = pin
    resolved["pickup_details"] = f"PIN {pin}"
    return resolved


# The PIN is derived at send time and never written back to the outbox row;
# see PIN_REF_KEY and the dispatcher for the retry and suppression paths.
