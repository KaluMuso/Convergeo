from __future__ import annotations

import logging
import os

import httpx
from app.services.vendor_coach.template import assert_coach_copy_safe

logger = logging.getLogger(__name__)

_SYSTEM = """You polish short weekly shop tips for Convergeo vendors in Zambia.
Rules:
- Keep every factual bullet from the draft; do not add numbers, products, or new claims.
- British English, warm and direct, under 220 words.
- Never mention prices, payouts, KYC, refunds, commissions, ZMW, kwacha, or money amounts.
- Keep the greeting, bullet list, and sign-off structure.
Return only the polished email body text."""


async def _call_openrouter_text(*, system: str, user: str) -> str:
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is not configured")
    url = os.environ.get("OPENROUTER_CHAT_URL", "https://openrouter.ai/api/v1/chat/completions")
    model = os.environ.get("VENDOR_COACH_AI_MODEL", "openai/gpt-4o-mini")
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": 0.2,
        "max_tokens": 400,
    }
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(url, headers=headers, json=body)
        response.raise_for_status()
        payload = response.json()
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise RuntimeError("OpenRouter returned no choices")
    message = choices[0].get("message", {}) if isinstance(choices[0], dict) else {}
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("OpenRouter returned empty content")
    return content.strip()


async def maybe_polish_coach_body(body: str, *, enabled: bool) -> tuple[str, bool]:
    if not enabled:
        return body, False
    assert_coach_copy_safe(body)
    try:
        polished = await _call_openrouter_text(system=_SYSTEM, user=body)
    except Exception:
        logger.warning("vendor coach AI polish failed; using template body", exc_info=True)
        return body, False
    try:
        assert_coach_copy_safe(polished)
    except ValueError:
        logger.warning("vendor coach AI polish returned unsafe copy; using template body")
        return body, False
    return polished, True