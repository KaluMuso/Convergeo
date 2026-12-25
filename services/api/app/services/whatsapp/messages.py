"""Text for the replies the WhatsApp webhook sends itself.

Read from a snapshot inside ``app`` because the API image has no ``packages`` folder.
Regenerate it with ``scripts/sync_whatsapp_messages.py``.
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

logger = logging.getLogger(__name__)

_PATH: Final = Path(__file__).resolve().parents[2] / "data" / "whatsapp_messages.json"


@lru_cache(maxsize=1)
def _snapshot() -> dict[str, Any]:
    try:
        data = json.loads(_PATH.read_text("utf-8"))
    except (OSError, ValueError) as exc:
        # A lost confirmation must never stop the webhook: STOP itself is already applied.
        logger.error("whatsapp.messages_unreadable", extra={"error_type": type(exc).__name__})
        return {}
    return data if isinstance(data, dict) else {}


def load_whatsapp_messages(locale: str) -> dict[str, Any]:
    """Messages for one language; empty when we have none, so the caller uses English."""
    messages = _snapshot().get(locale)
    return messages if isinstance(messages, dict) else {}
