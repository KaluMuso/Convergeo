"""OpenRouter vision call: one image in, JSON out."""

from __future__ import annotations

import os
from typing import Any

import httpx
from app.services.admin_category_ai.clients import OpenRouterBadReply, _extract_json

DEFAULT_VISION_MODEL = "openai/gpt-4o-mini"


async def call_openrouter_vision(
    *, system: str, user: str, image_url: str, max_tokens: int = 500
) -> tuple[dict[str, Any], str, int]:
    """Return (parsed JSON, model, total tokens). The image is fetched by the provider."""
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is not configured")
    url = os.environ.get("OPENROUTER_CHAT_URL", "https://openrouter.ai/api/v1/chat/completions")
    model = os.environ.get("AI_PHOTO_MODEL", DEFAULT_VISION_MODEL)
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user},
                    {"type": "image_url", "image_url": {"url": image_url, "detail": "low"}},
                ],
            },
        ],
        "temperature": 0.2,
        "max_tokens": max_tokens,
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(url, headers=headers, json=body)
        response.raise_for_status()
        payload = response.json()
    usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
    tokens = int(usage.get("total_tokens") or 0)
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise OpenRouterBadReply("OpenRouter returned no choices", tokens=tokens, model=model)
    message = choices[0].get("message", {}) if isinstance(choices[0], dict) else {}
    content = message.get("content") if isinstance(message, dict) else None
    parsed = _extract_json(content) if isinstance(content, str) else None
    if parsed is None:
        raise OpenRouterBadReply("OpenRouter returned unusable content", tokens=tokens, model=model)
    return parsed, model, tokens
