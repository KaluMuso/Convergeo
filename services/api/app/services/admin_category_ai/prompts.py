"""Prompt builders for category AI assist."""

from __future__ import annotations

BANNER_NEGATIVE = (
    "text, letters, words, numbers, watermark, logo, typography, caption, price, currency"
)


def icon_prompt(*, category_name: str, parent_name: str | None) -> tuple[str, str]:
    parent = f" under {parent_name}" if parent_name else ""
    prompt = (
        f"Flat minimal icon for the shopping category \"{category_name}\"{parent}. "
        "Single clear subject, no text, Zambia marketplace, readable at small size, "
        "simple shapes, solid background."
    )
    return prompt, "no text, letters, logos, watermarks, photorealistic product photos"


def banner_prompt(*, category_name: str, parent_name: str | None) -> tuple[str, str]:
    parent = f" under {parent_name}" if parent_name else ""
    prompt = (
        f"Wide abstract banner background for the category \"{category_name}\"{parent}. "
        "Soft gradient, thematic objects only, ecommerce discovery mood, Zambia, "
        "no readable text or brand marks."
    )
    return prompt, BANNER_NEGATIVE


def suggest_copy_prompt(*, category_name: str, parent_name: str | None) -> str:
    parent = f"Parent category: {parent_name}." if parent_name else ""
    return (
        f"Write banner title (max 60 chars) and description (max 160 chars) for a "
        f"Zambia ecommerce category named \"{category_name}\". {parent} "
        "Return JSON {\"title\":\"...\",\"description\":\"...\"} in English only."
    )


def translate_copy_prompt(*, title: str, description: str) -> str:
    return (
        "Translate this category banner copy from English. "
        "Return JSON with keys fr, zh, bem, nya. Title max 60 chars, description max 160. "
        f"English title: {title!r}. English description: {description!r}."
    )