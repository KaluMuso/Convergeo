"""Phone and row helpers shared by the WhatsApp safeguards."""

from __future__ import annotations

import re
from typing import Any

_DIGITS = re.compile(r"\D")
_E164 = re.compile(r"^\+[1-9]\d{7,14}$")


def e164(value: str | None) -> str | None:
    """``+<digits>``, or None when the value is not a full international number."""
    digits = _DIGITS.sub("", value or "")
    candidate = f"+{digits}"
    return candidate if len(digits) >= 11 and _E164.fullmatch(candidate) else None


def rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        return [data]
    return []
