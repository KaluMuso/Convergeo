"""Outbound clients for category AI (Cloudinary + OpenRouter)."""

from __future__ import annotations

import json
import logging
import os
import re
import uuid
from typing import Any, Literal
from urllib.parse import urlencode

import httpx
from app.media.cloudinary_signing import parse_cloudinary_url

logger = logging.getLogger(__name__)

MediaKind = Literal["icon", "banner"]
GENERATION_TAG = "admin_ai_candidate"
OPTION_COUNT = 3

_JSON_RE = re.compile(r"\{[\s\S]*\}")


def _cloudinary_creds() -> tuple[str, str, str]:
    raw = os.environ.get("CLOUDINARY_URL", "").strip()
    if not raw:
        raise RuntimeError("CLOUDINARY_URL is not configured")
    cloud_name, api_key, api_secret = parse_cloudinary_url(raw)
    return cloud_name, api_key, api_secret


def _extract_json(text: str) -> dict[str, Any] | None:
    match = _JSON_RE.search(text)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


async def generate_image_options(
    *,
    kind: MediaKind,
    prompt: str,
    negative_prompt: str,
    folder: str,
) -> list[dict[str, str]]:
    """Return exactly three Cloudinary public ids (candidate uploads)."""
    cloud_name, api_key, api_secret = _cloudinary_creds()
    session = str(uuid.uuid4())
    tag = f"{GENERATION_TAG}:{session}"
    results: list[dict[str, str]] = []
    async with httpx.AsyncClient(timeout=90.0) as client:
        for index in range(OPTION_COUNT):
            params = {
                "prompt": prompt,
                "negative_prompt": negative_prompt,
                "folder": folder,
                "tags": tag,
                "public_id": f"ai_{session}_{index}",
            }
            auth = (api_key, api_secret)
            url = f"https://api.cloudinary.com/v1_1/{cloud_name}/image/generate"
            response = await client.post(url, data=params, auth=auth)
            response.raise_for_status()
            payload = response.json()
            public_id = payload.get("public_id")
            if not isinstance(public_id, str) or not public_id:
                raise RuntimeError("Cloudinary generate missing public_id")
            results.append(
                {"public_id": public_id, "session_id": session, "option_index": str(index)}
            )
    return results


async def destroy_public_ids(public_ids: list[str]) -> None:
    if not public_ids:
        return
    cloud_name, api_key, api_secret = _cloudinary_creds()
    async with httpx.AsyncClient(timeout=30.0) as client:
        for public_id in public_ids:
            timestamp = int(__import__("time").time())
            to_sign = urlencode(sorted({"public_id": public_id, "timestamp": timestamp}.items()))
            import hashlib

            digest = hashlib.sha1(f"{to_sign}{api_secret}".encode()).hexdigest()
            url = f"https://api.cloudinary.com/v1_1/{cloud_name}/image/destroy"
            await client.post(
                url,
                data={
                    "public_id": public_id,
                    "timestamp": timestamp,
                    "api_key": api_key,
                    "signature": digest,
                },
            )


async def call_openrouter_json(*, system: str, user: str) -> tuple[dict[str, Any], str, int]:
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is not configured")
    url = os.environ.get("OPENROUTER_CHAT_URL", "https://openrouter.ai/api/v1/chat/completions")
    model = os.environ.get("ADMIN_AI_TEXT_MODEL", "openai/gpt-4o-mini")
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
    usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
    total_tokens = int(usage.get("total_tokens") or 0)
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise RuntimeError("OpenRouter returned no choices")
    content = choices[0].get("message", {}).get("content") if isinstance(choices[0], dict) else None
    if not isinstance(content, str):
        raise RuntimeError("OpenRouter returned empty content")
    parsed = _extract_json(content)
    if parsed is None:
        raise RuntimeError("OpenRouter returned non-JSON content")
    return parsed, model, total_tokens


def icon_folder() -> str:
    return "categories/icons"


def banner_folder() -> str:
    return "categories/banners"


def validate_banner_negative(negative: str) -> bool:
    lowered = negative.lower()
    return "text" in lowered and "letter" in lowered
