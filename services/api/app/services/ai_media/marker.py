"""The one rule that says a Cloudinary asset is an AI illustration (no heavy imports)."""

from __future__ import annotations

MARKER = "/illustration/"


def is_illustration(public_id: str) -> bool:
    return MARKER in f"/{public_id}"
