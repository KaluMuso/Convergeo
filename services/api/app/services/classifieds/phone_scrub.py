"""Scrub phone-shaped content from classified listing text fields."""

from __future__ import annotations

import re

from app.services.moderation.contact_strip import strip_contacts

_LOOKALIKE_RE = re.compile(r"[Oo]")
_I_RE = re.compile(r"(?<=\d)[lI](?=\d)|(?<=\d)[lI](?=$)|^[lI](?=\d)")


def _normalize_lookalikes(text: str) -> str:
    text = _LOOKALIKE_RE.sub("0", text)
    return _I_RE.sub("1", text)


def scrub_classified_text(value: str | None) -> str:
    if not value:
        return ""
    return strip_contacts(_normalize_lookalikes(value)).clean_text