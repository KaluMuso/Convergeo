"""Estimated cost per use, one table for the guard and the admin screen.

Cloudinary figures are transformation counts (1 credit = 1,000) from the 28 Nov
check of our plan; re-verify in the Cloudinary console before raising any cap.
``None`` credits means unmeasured (text-to-image).
"""

from __future__ import annotations

from typing import Any, Final

from app.services.ai_media import flags

#: milli-credits per call (75 transformations = 0.075 credit = 75 milli-credits).
COSTS: Final[dict[str, dict[str, Any]]] = {
    flags.PHOTO_LISTING: {
        "provider": "openrouter_vision",
        "est_usd": "0.0033",
        "cloudinary_milli_credits": 0,
        "basis": "one photo at low detail plus about 300 output tokens at the text rate",
    },
    flags.IMAGE_BG: {
        "provider": "cloudinary",
        "est_usd": "0",
        "cloudinary_milli_credits": 75,
        "basis": "e_background_removal, 75 transformations",
    },
    flags.IMAGE_ENHANCE: {
        "provider": "cloudinary",
        "est_usd": "0",
        "cloudinary_milli_credits": 100,
        "basis": "enhance/upscale, 100 transformations",
    },
    flags.TRANSLATE_LISTING: {
        "provider": "openrouter_text",
        "est_usd": "0.0005",
        "cloudinary_milli_credits": 0,
        "basis": "one call, English + French + Chinese, about 3k tokens",
    },
    flags.ILLUSTRATION: {
        "provider": "cloudinary_generate",
        "est_usd": "0.04",
        "cloudinary_milli_credits": None,
        "basis": "text-to-image never measured; existing image unit rate",
    },
}


def cost_table() -> list[dict[str, Any]]:
    return [{"flag": flag, **row} for flag, row in COSTS.items()]
