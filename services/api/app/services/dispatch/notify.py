"""Rider handover code for notifications: the outbox stores a reference, never the code.

The code is read from the dispatch record at send time, in memory only, and filled into the
message text. The resolved text is never written back to ``notification_outbox`` (not on
retry, suppression or channel fallback), the same way the pickup PIN works.
"""

from __future__ import annotations

import logging
from typing import Any

from app.logging import error_fields

logger = logging.getLogger(__name__)

HANDOVER_REF_KEY = "handover_code_ref"


class HandoverResolveTransientError(Exception):
    """A temporary failure reading the code; the row must stay retryable."""


def build_handover_ref(*, order_id: str) -> dict[str, Any]:
    return {"order_id": order_id}


def resolve_handover_secrets(payload: dict[str, Any]) -> dict[str, Any] | None:
    """A send-time copy of ``payload`` with the handover code added to ``tracking_info``.

    * No reference: returned unchanged.
    * Reference and an active dispatch with a code: copy with the code in the text.
    * Reference but no active dispatch or code (delivery over, cancelled): ``None``, so the
      caller does not send a code that no longer works.
    * Temporary failure: raises ``HandoverResolveTransientError``.
    The input payload is never changed.
    """
    ref = payload.get(HANDOVER_REF_KEY)
    if ref is None:
        return payload
    order_id = ref.get("order_id") if isinstance(ref, dict) else None
    if not isinstance(order_id, str) or not order_id:
        return None
    try:
        from app.services.dispatch import service as dispatch_service

        view = dispatch_service.party_dispatch_view(order_id, include_handover_code=True)
    except Exception as exc:
        logger.warning("handover code resolve failed", extra=error_fields())
        raise HandoverResolveTransientError(type(exc).__name__) from exc
    if isinstance(view, dict) and view.get("handover_code_lookup_failed"):
        # The code could not be read just now: try again later, do not drop the message.
        raise HandoverResolveTransientError("handover_code_lookup_failed")
    code = view.get("handover_code") if isinstance(view, dict) else None
    if not isinstance(code, str) or not code:
        return None
    resolved = {k: v for k, v in payload.items() if k != HANDOVER_REF_KEY}
    base = str(resolved.get("tracking_info") or "").strip()
    resolved["tracking_info"] = f"{base} Give the rider your handover code {code} on delivery."
    return resolved
