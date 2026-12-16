"""Per-feature flags for AI listing media. Fail closed: no row or a read error is OFF."""

from __future__ import annotations

from typing import Any, Final

from app.errors import AppError
from app.services.admin_category_ai.guard import is_admin_ai_enabled

PHOTO_LISTING: Final = "ai_photo_listing"
IMAGE_BG: Final = "ai_image_bg"
IMAGE_ENHANCE: Final = "ai_image_enhance"
TRANSLATE_LISTING: Final = "ai_translate_listing"
ILLUSTRATION: Final = "ai_illustration"
ALL_FLAGS: Final = (PHOTO_LISTING, IMAGE_BG, IMAGE_ENHANCE, TRANSLATE_LISTING, ILLUSTRATION)


def _flag_row(client: Any, flag: str) -> bool:
    try:
        data = (
            client.table("feature_flags")
            .select("enabled")
            .eq("flag", flag)
            .maybe_single()
            .execute()
            .data
        )
    except Exception:
        return False
    return bool(isinstance(data, dict) and data.get("enabled"))


def is_feature_on(client: Any, flag: str, *, master_on: bool | None = None) -> bool:
    """True only when the feature flag AND the master AI switch are both on."""
    if not _flag_row(client, flag):
        return False
    return is_admin_ai_enabled(client) if master_on is None else master_on


def assert_feature_on(client: Any, flag: str) -> None:
    if not is_feature_on(client, flag):
        # 404, not 403: with the flag off the feature must look like it does not exist.
        raise AppError(
            code="ai_media.disabled",
            message="aiMedia.disabled",
            http_status=404,
            details={"i18n_key": "aiMedia.disabled"},
        )


def enabled_features(client: Any) -> dict[str, bool]:
    master = is_admin_ai_enabled(client)  # read once, not per flag
    return {flag: master and _flag_row(client, flag) for flag in ALL_FLAGS}
