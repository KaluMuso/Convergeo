"""Admin category AI assist endpoints (flag-gated)."""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal
from uuid import UUID

from app.core.auth import CurrentUser, require_role
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router as admin_router
from app.schemas.base import StrictModel
from app.services.admin_category_ai import (
    assert_admin_ai_enabled,
    clients,
    consume_daily_quota,
    cost_log,
    is_admin_ai_enabled,
    prompts,
    record_admin_ai_spend,
)
from app.services.admin_category_ai.guard import estimate_cost_micros, raise_if_monthly_killed
from app.services.categories.presentation import (
    BANNER_PREFIX,
    ICON_PREFIX,
    MAX_BANNER_DESCRIPTION_CHARS,
    MAX_BANNER_TITLE_CHARS,
    validate_public_id,
)
from fastapi import APIRouter, Depends, Query
from pydantic import Field, model_validator

ai_router = APIRouter(prefix="/config/categories/ai", tags=["admin-config"])


class GenerateImagesRequest(StrictModel):
    kind: Literal["icon", "banner"]
    category_name: str = Field(min_length=2, max_length=120)
    parent_name: str | None = Field(default=None, max_length=120)


class ImageOption(StrictModel):
    public_id: str
    session_id: str
    option_index: int


class GenerateImagesResponse(StrictModel):
    options: list[ImageOption]
    session_id: str


class AdoptImageRequest(StrictModel):
    kind: Literal["icon", "banner"]
    session_id: UUID
    chosen_public_id: str = Field(min_length=3, max_length=255)
    other_public_ids: list[str] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def _validate_session_ids(self) -> AdoptImageRequest:
        """Only candidates generated in this session may be adopted or destroyed.

        other_public_ids feed a signed Cloudinary destroy call, so anything outside
        `<prefix>ai_<session>_<n>` (e.g. a product photo) must be rejected.
        """
        prefix = ICON_PREFIX if self.kind == "icon" else BANNER_PREFIX
        pattern = re.compile(rf"^{re.escape(prefix)}ai_{self.session_id}_[0-9]$")
        cleaned_chosen = validate_public_id(self.chosen_public_id, field="public_id", prefix=prefix)
        if not cleaned_chosen or not pattern.fullmatch(cleaned_chosen):
            raise ValueError("public_id invalid")
        cleaned_others: list[str] = []
        for value in self.other_public_ids:
            cleaned = validate_public_id(value, field="public_id", prefix=prefix)
            if not cleaned or not pattern.fullmatch(cleaned):
                raise ValueError("public_id invalid")
            cleaned_others.append(cleaned)
        self.chosen_public_id = cleaned_chosen
        self.other_public_ids = cleaned_others
        return self


class AdoptImageResponse(StrictModel):
    public_id: str


class SuggestCopyRequest(StrictModel):
    category_name: str = Field(min_length=2, max_length=120)
    parent_name: str | None = Field(default=None, max_length=120)


class SuggestCopyResponse(StrictModel):
    title: str
    description: str


class TranslateCopyRequest(StrictModel):
    title_en: str = Field(min_length=1, max_length=MAX_BANNER_TITLE_CHARS)
    description_en: str = Field(min_length=1, max_length=MAX_BANNER_DESCRIPTION_CHARS)


class TranslateCopyResponse(StrictModel):
    banner_title_i18n: dict[str, str]
    banner_description_i18n: dict[str, str]
    banner_title_native_review: dict[str, str]
    banner_description_native_review: dict[str, str]


class AiStatusResponse(StrictModel):
    enabled: bool


class CostLogRow(StrictModel):
    id: str
    actor_id: str | None
    kind: str
    action: str
    model: str | None
    units: int
    est_cost_usd_micros: int
    outcome: str
    created_at: str


def _require_enabled(client: Any, kind: Literal["image", "text"] = "image") -> None:
    assert_admin_ai_enabled(client)
    raise_if_monthly_killed(client, kind)


def _category_row(client: Any, category_id: str) -> dict[str, Any]:
    response = (
        client.table("categories")
        .select("id,slug,name")
        .eq("id", category_id)
        .maybe_single()
        .execute()
    )
    data = getattr(response, "data", None)
    if not isinstance(data, dict):
        raise AppError(code="not_found", message="Category not found", http_status=404)
    return data


@ai_router.get("/status", response_model=AiStatusResponse)
def ai_status(
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> AiStatusResponse:
    return AiStatusResponse(enabled=is_admin_ai_enabled(service_client.client))


@ai_router.get("/cost-log", response_model=list[CostLogRow])
def list_cost_log(
    _: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[Any, Depends(get_supabase_client)],
    limit: int = Query(default=50, ge=1, le=200),
) -> list[CostLogRow]:
    _require_enabled(service_client.client)
    response = (
        service_client.client.table(cost_log.TABLE)
        .select("id,actor_id,kind,action,model,units,est_cost_usd_micros,outcome,created_at")
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    data = getattr(response, "data", None)
    rows = [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []
    return [CostLogRow.model_validate(row) for row in rows]


@ai_router.post("/{category_id}/generate-images", response_model=GenerateImagesResponse)
async def generate_images(
    category_id: UUID,
    body: GenerateImagesRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> GenerateImagesResponse:
    client = service_client.client
    _require_enabled(client)
    consume_daily_quota(client=client, kind="image", units_per_request=clients.OPTION_COUNT)
    _category_row(client, str(category_id))
    if body.kind == "icon":
        prompt, negative = prompts.icon_prompt(
            category_name=body.category_name, parent_name=body.parent_name
        )
        folder = clients.icon_folder()
    else:
        prompt, negative = prompts.banner_prompt(
            category_name=body.category_name, parent_name=body.parent_name
        )
        if not clients.validate_banner_negative(negative):
            raise AppError(
                code="config_error", message="Banner negative prompt misconfigured", http_status=500
            )
        folder = clients.banner_folder()
    micros = estimate_cost_micros(
        kind="image", units=clients.OPTION_COUNT, model="image_gen", client=client
    )
    try:
        raw = await clients.generate_image_options(
            kind=body.kind, prompt=prompt, negative_prompt=negative, folder=folder
        )
        record_admin_ai_spend(client=client, micros=micros)
        cost_log.write_cost_log(
            client,
            actor_id=current_user.id,
            kind="image",
            action=f"generate_{body.kind}",
            model="cloudinary_gen",
            units=clients.OPTION_COUNT,
            est_cost_usd_micros=micros,
            outcome="success",
            detail={"category_id": str(category_id), "session_id": raw[0]["session_id"]},
        )
    except Exception as exc:
        cost_log.write_cost_log(
            client,
            actor_id=current_user.id,
            kind="image",
            action=f"generate_{body.kind}",
            model="cloudinary_gen",
            units=0,
            est_cost_usd_micros=0,
            outcome="failure",
            detail={"category_id": str(category_id), "error": str(exc)},
        )
        raise AppError(
            code="admin_ai.generate_failed",
            message="admin.config.categories.ai.generateFailed",
            http_status=502,
            details={"i18n_key": "admin.config.categories.ai.generateFailed"},
        ) from exc
    session_id = raw[0]["session_id"]
    options = [
        ImageOption(
            public_id=item["public_id"],
            session_id=session_id,
            option_index=int(item["option_index"]),
        )
        for item in raw
    ]
    return GenerateImagesResponse(options=options, session_id=session_id)


@ai_router.post("/{category_id}/adopt-image", response_model=AdoptImageResponse)
async def adopt_image(
    category_id: UUID,
    body: AdoptImageRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> AdoptImageResponse:
    client = service_client.client
    _require_enabled(client)
    _category_row(client, str(category_id))
    to_destroy = [pid for pid in body.other_public_ids if pid and pid != body.chosen_public_id]
    try:
        await clients.destroy_public_ids(to_destroy)
        cost_log.write_cost_log(
            client,
            actor_id=current_user.id,
            kind="image",
            action="adopt_image",
            model=None,
            units=len(to_destroy),
            est_cost_usd_micros=0,
            outcome="success",
            detail={"category_id": str(category_id), "kept": body.chosen_public_id},
        )
    except Exception as exc:
        cost_log.write_cost_log(
            client,
            actor_id=current_user.id,
            kind="image",
            action="adopt_image",
            model=None,
            units=0,
            est_cost_usd_micros=0,
            outcome="failure",
            detail={"error": str(exc)},
        )
        raise
    return AdoptImageResponse(public_id=body.chosen_public_id)


@ai_router.post("/{category_id}/suggest-copy", response_model=SuggestCopyResponse)
async def suggest_copy(
    category_id: UUID,
    body: SuggestCopyRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> SuggestCopyResponse:
    client = service_client.client
    _require_enabled(client, "text")
    consume_daily_quota(client=client, kind="text")
    _category_row(client, str(category_id))
    user_prompt = prompts.suggest_copy_prompt(
        category_name=body.category_name, parent_name=body.parent_name
    )
    try:
        parsed, model, tokens = await clients.call_openrouter_json(
            system="You write concise ecommerce category marketing copy for Zambia.",
            user=user_prompt,
        )
        title = str(parsed.get("title", ""))[:MAX_BANNER_TITLE_CHARS]
        description = str(parsed.get("description", ""))[:MAX_BANNER_DESCRIPTION_CHARS]
        micros = estimate_cost_micros(kind="text", units=tokens, model=model, client=client)
        record_admin_ai_spend(client=client, micros=micros, kind="text")
        cost_log.write_cost_log(
            client,
            actor_id=current_user.id,
            kind="text",
            action="suggest_copy",
            model=model,
            units=tokens,
            est_cost_usd_micros=micros,
            outcome="success",
            detail={"category_id": str(category_id)},
        )
    except Exception as exc:
        cost_log.write_cost_log(
            client,
            actor_id=current_user.id,
            kind="text",
            action="suggest_copy",
            model=None,
            units=0,
            est_cost_usd_micros=0,
            outcome="failure",
            detail={"error": str(exc)},
        )
        raise AppError(
            code="admin_ai.suggest_failed",
            message="admin.config.categories.ai.suggestFailed",
            http_status=502,
            details={"i18n_key": "admin.config.categories.ai.suggestFailed"},
        ) from exc
    return SuggestCopyResponse(title=title, description=description)


@ai_router.post("/{category_id}/translate-copy", response_model=TranslateCopyResponse)
async def translate_copy(
    category_id: UUID,
    body: TranslateCopyRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> TranslateCopyResponse:
    client = service_client.client
    _require_enabled(client, "text")
    consume_daily_quota(client=client, kind="text")
    _category_row(client, str(category_id))
    user_prompt = prompts.translate_copy_prompt(
        title=body.title_en, description=body.description_en
    )
    try:
        parsed, model, tokens = await clients.call_openrouter_json(
            system="You are a professional translator for an ecommerce marketplace.",
            user=user_prompt,
        )
        micros = estimate_cost_micros(kind="text", units=tokens, model=model, client=client)
        record_admin_ai_spend(client=client, micros=micros, kind="text")
        cost_log.write_cost_log(
            client,
            actor_id=current_user.id,
            kind="text",
            action="translate_copy",
            model=model,
            units=tokens,
            est_cost_usd_micros=micros,
            outcome="success",
            detail={"category_id": str(category_id)},
        )
    except Exception as exc:
        cost_log.write_cost_log(
            client,
            actor_id=current_user.id,
            kind="text",
            action="translate_copy",
            model=None,
            units=0,
            est_cost_usd_micros=0,
            outcome="failure",
            detail={"error": str(exc)},
        )
        raise AppError(
            code="admin_ai.translate_failed",
            message="admin.config.categories.ai.translateFailed",
            http_status=502,
            details={"i18n_key": "admin.config.categories.ai.translateFailed"},
        ) from exc

    def _field(key: str, mx: int) -> str:
        raw = parsed.get(key)
        if not isinstance(raw, str):
            return ""
        return raw.strip()[:mx]

    title_i18n = {
        "en": body.title_en.strip(),
        "fr": _field("fr", MAX_BANNER_TITLE_CHARS),
        "zh": _field("zh", MAX_BANNER_TITLE_CHARS),
        "bem": _field("bem", MAX_BANNER_TITLE_CHARS),
        "nya": _field("nya", MAX_BANNER_TITLE_CHARS),
    }
    desc_i18n = {
        "en": body.description_en.strip(),
        "fr": _field("fr", MAX_BANNER_DESCRIPTION_CHARS),
        "zh": _field("zh", MAX_BANNER_DESCRIPTION_CHARS),
        "bem": _field("bem", MAX_BANNER_DESCRIPTION_CHARS),
        "nya": _field("nya", MAX_BANNER_DESCRIPTION_CHARS),
    }
    title_review = {"bem": "draft", "nya": "draft"}
    desc_review = {"bem": "draft", "nya": "draft"}
    return TranslateCopyResponse(
        banner_title_i18n={k: v for k, v in title_i18n.items() if v},
        banner_description_i18n={k: v for k, v in desc_i18n.items() if v},
        banner_title_native_review=title_review,
        banner_description_native_review=desc_review,
    )


admin_router.include_router(ai_router)
