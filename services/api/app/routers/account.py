from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from app.core.auth import CurrentUser, get_current_user
from app.core.ratelimit_policies import enforce_registered_policy
from app.core.supabase import get_user_client
from app.deps import SupabaseServiceClient, get_supabase_client
from app.errors import AppError
from app.services.pilot_hide import WISHLIST_FLAG, require_pilot_hide
from app.services.profile_consent import update_profile_if_unchanged
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StrictBool
from supabase import Client


def _require_wishlist_flag(
    service: Annotated[SupabaseServiceClient, Depends(get_supabase_client)],
) -> None:
    require_pilot_hide(service, WISHLIST_FLAG)


router = APIRouter(
    prefix="/account",
    tags=["account"],
    dependencies=[Depends(enforce_registered_policy)],
)
SUPPORTED_LOCALES = frozenset({"en", "bem", "nya", "fr"})


class ProfileResponse(BaseModel):
    id: str
    phone: str | None = None
    display_name: str | None = None
    locale: str


class ProfilePatchRequest(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    locale: str | None = None


AREA_SLUG_PATTERN = r"^[a-z0-9_]{2,40}$"
AddressType = Literal["home", "work"]


class AddressResponse(BaseModel):
    id: str
    label: str | None = None
    landmark: str
    lat: float | None = None
    lng: float | None = None
    phone: str | None = None
    area_slug: str | None = None
    address_type: AddressType = "home"


class AddressCreateRequest(BaseModel):
    label: str | None = Field(default=None, max_length=80)
    landmark: str = Field(min_length=1, max_length=500)
    lat: float | None = None
    lng: float | None = None
    phone: str | None = Field(default=None, max_length=20)
    #: Picked from ``GET /public/config/areas``; checked against active areas.
    area_slug: str | None = Field(default=None, pattern=AREA_SLUG_PATTERN)
    address_type: AddressType = "home"


class AddressPatchRequest(BaseModel):
    label: str | None = Field(default=None, max_length=80)
    landmark: str | None = Field(default=None, min_length=1, max_length=500)
    lat: float | None = None
    lng: float | None = None
    phone: str | None = Field(default=None, max_length=20)
    area_slug: str | None = Field(default=None, pattern=AREA_SLUG_PATTERN)
    address_type: AddressType | None = None


class NotificationPrefs(BaseModel):
    whatsapp: bool = True
    sms: bool = True
    email: bool = True
    # "Send me offers": marketing email consent. Off until the customer switches it on
    # themselves; the general ``email`` preference above never counts as agreeing to offers.
    marketing_email: bool = False


#: Where "Send me offers" was switched on. Server-set; the request body has no such field.
MARKETING_EMAIL_OPT_IN_SOURCE = "account_preferences"

VALID_ONBOARDING_INTERESTS = frozenset(
    {"electronics", "fashion", "groceries", "services", "events"},
)


class OnboardingState(BaseModel):
    interests: list[str] = Field(default_factory=list)
    completed_at: str | None = None


class PreferencesResponse(BaseModel):
    notif_prefs: NotificationPrefs
    whatsapp_opt_in_at: str | None = None
    onboarding: OnboardingState


class PreferencesPatchRequest(BaseModel):
    whatsapp: bool | None = None
    sms: bool | None = None
    email: bool | None = None
    marketing_email: StrictBool | None = None


class OnboardingCompleteRequest(BaseModel):
    interests: list[str] = Field(default_factory=list)
    locale: str | None = None


def _user_client(current_user: CurrentUser) -> Client:
    return get_user_client(current_user.token)


def _parse_profile_row(row: dict[str, Any]) -> ProfileResponse:
    return ProfileResponse(
        id=str(row["id"]),
        phone=row.get("phone"),
        display_name=row.get("display_name"),
        locale=str(row.get("locale") or "en"),
    )


def _ensure_area_exists(client: Any, area_slug: str) -> None:
    """A picked area must be an active row of ``public.areas`` (readable by everyone)."""
    response = (
        client.table("areas").select("slug").eq("slug", area_slug).eq("active", True).execute()
    )
    rows = _extract_data(response)
    if not isinstance(rows, list) or not rows:
        raise AppError(
            code="validation_error",
            message="Unknown delivery area",
            http_status=422,
            details={"field": "area_slug"},
        )


def _parse_address_row(row: dict[str, Any]) -> AddressResponse:
    return AddressResponse(
        id=str(row["id"]),
        label=row.get("label"),
        landmark=str(row["landmark"]),
        lat=row.get("lat"),
        lng=row.get("lng"),
        phone=row.get("phone"),
        area_slug=row.get("area_slug") if isinstance(row.get("area_slug"), str) else None,
        address_type="work" if row.get("address_type") == "work" else "home",
    )


def _normalize_notif_prefs(raw: Any) -> NotificationPrefs:
    if not isinstance(raw, dict):
        return NotificationPrefs()

    return NotificationPrefs(
        whatsapp=bool(raw.get("whatsapp", True)),
        sms=bool(raw.get("sms", True)),
        email=bool(raw.get("email", True)),
        # Strict: only an explicit True counts. Older rows have no key, so everyone starts off.
        marketing_email=raw.get("marketing_email") is True,
    )


def _extract_onboarding(raw: Any) -> OnboardingState:
    if not isinstance(raw, dict):
        return OnboardingState()
    onboarding = raw.get("onboarding")
    if not isinstance(onboarding, dict):
        return OnboardingState()
    interests_raw = onboarding.get("interests")
    interests: list[str] = []
    if isinstance(interests_raw, list):
        interests = [str(item) for item in interests_raw if str(item) in VALID_ONBOARDING_INTERESTS]
    completed_at = onboarding.get("completed_at")
    return OnboardingState(
        interests=interests,
        completed_at=str(completed_at) if isinstance(completed_at, str) else None,
    )


def _merge_notif_prefs(raw: Any, channel_prefs: NotificationPrefs) -> dict[str, Any]:
    merged: dict[str, Any] = dict(raw) if isinstance(raw, dict) else {}
    merged.update(channel_prefs.model_dump())
    return merged


def _preferences_response(raw: Any, opt_in_at: Any = None) -> PreferencesResponse:
    prefs = _normalize_notif_prefs(raw)
    opted_in = isinstance(opt_in_at, str) and bool(opt_in_at)
    # No recorded opt-in means WhatsApp is off, whatever the stored preference says.
    prefs.whatsapp = prefs.whatsapp and opted_in
    return PreferencesResponse(
        notif_prefs=prefs,
        whatsapp_opt_in_at=opt_in_at if opted_in else None,
        onboarding=_extract_onboarding(raw),
    )


def _validate_locale(locale: str | None) -> str:
    if locale is None:
        raise AppError(
            code="validation_error",
            message="locale is required",
            http_status=422,
        )
    normalized = locale.strip().lower()
    if normalized not in SUPPORTED_LOCALES:
        raise AppError(
            code="validation_error",
            message="Unsupported locale",
            http_status=422,
            details={"locale": locale, "supported": sorted(SUPPORTED_LOCALES)},
        )
    return normalized


def _ensure_address_owner(row: dict[str, Any] | None, user_id: str) -> dict[str, Any]:
    if not row:
        raise AppError(
            code="not_found",
            message="Address not found",
            http_status=404,
        )
    if str(row.get("user_id")) != user_id:
        raise AppError(
            code="forbidden",
            message="You cannot access this address",
            http_status=403,
        )
    return row


def _extract_data(response: object | None) -> Any:
    if response is None:
        return None
    return getattr(response, "data", None)


def _fetch_profile(client: Client, user_id: str) -> ProfileResponse:
    response = client.table("profiles").select("*").eq("id", user_id).maybe_single().execute()
    row = _extract_data(response)
    if not isinstance(row, dict):
        raise AppError(
            code="not_found",
            message="Profile not found",
            http_status=404,
        )
    return _parse_profile_row(row)


@router.get("/profile", response_model=ProfileResponse)
def get_profile(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> ProfileResponse:
    client = _user_client(current_user)
    return _fetch_profile(client, current_user.id)


@router.patch("/profile", response_model=ProfileResponse)
def patch_profile(
    body: ProfilePatchRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> ProfileResponse:
    if body.display_name is None and body.locale is None:
        raise AppError(
            code="validation_error",
            message="At least one field must be provided",
            http_status=422,
        )

    updates: dict[str, Any] = {}
    if body.display_name is not None:
        updates["display_name"] = body.display_name.strip() or None
    if body.locale is not None:
        updates["locale"] = _validate_locale(body.locale)

    client = _user_client(current_user)
    response = client.table("profiles").update(updates).eq("id", current_user.id).execute()
    rows = _extract_data(response)
    if not isinstance(rows, list) or not rows:
        return _fetch_profile(client, current_user.id)

    row = rows[0]
    if not isinstance(row, dict):
        return _fetch_profile(client, current_user.id)
    return _parse_profile_row(row)


@router.get("/addresses", response_model=list[AddressResponse])
def list_addresses(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> list[AddressResponse]:
    client = _user_client(current_user)
    response = (
        client.table("addresses")
        .select("id,label,landmark,lat,lng,phone,area_slug,address_type")
        .eq("user_id", current_user.id)
        .order("created_at")
        .execute()
    )
    rows = _extract_data(response)
    if not isinstance(rows, list):
        return []
    return [_parse_address_row(row) for row in rows if isinstance(row, dict)]


@router.post("/addresses", response_model=AddressResponse, status_code=201)
def create_address(
    body: AddressCreateRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> AddressResponse:
    payload = {
        "user_id": current_user.id,
        "label": body.label.strip() if body.label else None,
        "landmark": body.landmark.strip(),
        "lat": body.lat,
        "lng": body.lng,
        "phone": body.phone.strip() if body.phone else None,
        "area_slug": body.area_slug,
        "address_type": body.address_type,
    }
    client = _user_client(current_user)
    if body.area_slug is not None:
        _ensure_area_exists(client, body.area_slug)
    response = client.table("addresses").insert(payload).execute()
    rows = _extract_data(response)
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        raise AppError(
            code="internal_error",
            message="Failed to create address",
            http_status=500,
        )
    return _parse_address_row(rows[0])


@router.get("/addresses/{address_id}", response_model=AddressResponse)
def get_address(
    address_id: str,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> AddressResponse:
    client = _user_client(current_user)
    response = (
        client.table("addresses")
        .select("id,user_id,label,landmark,lat,lng,phone,area_slug,address_type")
        .eq("id", address_id)
        .maybe_single()
        .execute()
    )
    row = _extract_data(response)
    if not isinstance(row, dict):
        raise AppError(
            code="not_found",
            message="Address not found",
            http_status=404,
        )
    _ensure_address_owner(row, current_user.id)
    return _parse_address_row(row)


@router.patch("/addresses/{address_id}", response_model=AddressResponse)
def patch_address(
    address_id: str,
    body: AddressPatchRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> AddressResponse:
    if (
        body.label is None
        and body.landmark is None
        and body.lat is None
        and body.lng is None
        and body.phone is None
        and body.area_slug is None
        and body.address_type is None
    ):
        raise AppError(
            code="validation_error",
            message="At least one field must be provided",
            http_status=422,
        )

    client = _user_client(current_user)
    existing_response = (
        client.table("addresses")
        .select("id,user_id,label,landmark,lat,lng,phone,area_slug,address_type")
        .eq("id", address_id)
        .maybe_single()
        .execute()
    )
    existing = _extract_data(existing_response)
    if not isinstance(existing, dict):
        raise AppError(
            code="not_found",
            message="Address not found",
            http_status=404,
        )
    _ensure_address_owner(existing, current_user.id)

    updates: dict[str, Any] = {}
    if body.label is not None:
        updates["label"] = body.label.strip() or None
    if body.landmark is not None:
        updates["landmark"] = body.landmark.strip()
    if body.lat is not None:
        updates["lat"] = body.lat
    if body.lng is not None:
        updates["lng"] = body.lng
    if body.phone is not None:
        updates["phone"] = body.phone.strip() or None
    if body.area_slug is not None:
        _ensure_area_exists(client, body.area_slug)
        updates["area_slug"] = body.area_slug
    if body.address_type is not None:
        updates["address_type"] = body.address_type

    response = client.table("addresses").update(updates).eq("id", address_id).execute()
    rows = _extract_data(response)
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        return _parse_address_row(rows[0])
    return _parse_address_row({**existing, **updates})


# Order states in which the delivery address is still needed to hand goods over.
_ADDRESS_LOCKING_ORDER_STATUSES: tuple[str, ...] = (
    "placed",
    "confirmed",
    "processing",
    "ready",
    "shipped",
)


@router.delete("/addresses/{address_id}", status_code=204)
def delete_address(
    address_id: str,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> None:
    client = _user_client(current_user)
    existing_response = (
        client.table("addresses").select("id,user_id").eq("id", address_id).maybe_single().execute()
    )
    existing = _extract_data(existing_response)
    if not isinstance(existing, dict):
        raise AppError(
            code="not_found",
            message="Address not found",
            http_status=404,
        )
    _ensure_address_owner(existing, current_user.id)
    # orders.address_id is ON DELETE SET NULL and the courier reads the drop-off
    # live from this row, so deleting it would strip the destination from an
    # order that is still on its way.
    in_flight = (
        client.table("orders")
        .select("id")
        .eq("address_id", address_id)
        .in_("status", list(_ADDRESS_LOCKING_ORDER_STATUSES))
        .limit(1)
        .execute()
    )
    in_flight_rows = _extract_data(in_flight)
    if isinstance(in_flight_rows, list) and in_flight_rows:
        raise AppError(
            code="account.address_in_use",
            message="This address is on an order that has not been delivered yet",
            http_status=409,
            details={"address_id": address_id},
        )
    client.table("addresses").delete().eq("id", address_id).execute()


@router.get("/preferences", response_model=PreferencesResponse)
def get_preferences(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> PreferencesResponse:
    client = _user_client(current_user)
    response = (
        client.table("profiles")
        .select("notif_prefs, whatsapp_opt_in_at")
        .eq("id", current_user.id)
        .maybe_single()
        .execute()
    )
    row = _extract_data(response)
    if not isinstance(row, dict):
        raise AppError(
            code="not_found",
            message="Profile not found",
            http_status=404,
        )
    return _preferences_response(row.get("notif_prefs"), row.get("whatsapp_opt_in_at"))


@router.patch("/preferences", response_model=PreferencesResponse)
def patch_preferences(
    body: PreferencesPatchRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SupabaseServiceClient, Depends(get_supabase_client)],
) -> PreferencesResponse:
    if (
        body.whatsapp is None
        and body.sms is None
        and body.email is None
        and body.marketing_email is None
    ):
        raise AppError(
            code="validation_error",
            message="At least one preference must be provided",
            http_status=422,
        )

    outcome: dict[str, Any] = {}

    def build(row: dict[str, Any]) -> dict[str, Any]:
        raw_prefs = row.get("notif_prefs")
        merged_channels = _normalize_notif_prefs(raw_prefs).model_dump()
        if body.whatsapp is not None:
            merged_channels["whatsapp"] = body.whatsapp
        if body.sms is not None:
            merged_channels["sms"] = body.sms
        if body.email is not None:
            merged_channels["email"] = body.email
        if body.marketing_email is not None:
            merged_channels["marketing_email"] = body.marketing_email
        merged = _merge_notif_prefs(raw_prefs, NotificationPrefs(**merged_channels))
        if body.marketing_email is True and not (
            isinstance(raw_prefs, dict) and raw_prefs.get("marketing_email") is True
        ):
            # Consent evidence: when and where, both set here and never taken from the
            # request body. This endpoint is the account preferences page's save.
            merged["marketing_email_opt_in_at"] = datetime.now(UTC).isoformat()
            merged["marketing_email_opt_in_source"] = MARKETING_EMAIL_OPT_IN_SOURCE
        elif body.marketing_email is False:
            merged.pop("marketing_email_opt_in_at", None)
            merged.pop("marketing_email_opt_in_source", None)

        # The opt-in timestamp is consent evidence for the number on the profile right now.
        # It is written with the service-role client (the profiles trigger rejects owner
        # writes, so a client cannot forge or backdate it) in the SAME statement as the
        # preference, and only if the row is unchanged since it was read: a phone change or
        # a STOP that lands in between makes this write match nothing and we rebuild from the
        # new state instead of putting consent back.
        opt_in_at: str | None = row.get("whatsapp_opt_in_at")
        updates: dict[str, Any] = {"notif_prefs": merged}
        if body.whatsapp is True and not opt_in_at:
            opt_in_at = datetime.now(UTC).isoformat()  # first tick records when
            updates["whatsapp_opt_in_at"] = opt_in_at
        elif body.whatsapp is False and opt_in_at:
            opt_in_at = None
            updates["whatsapp_opt_in_at"] = None
        outcome["merged"] = merged
        outcome["opt_in_at"] = opt_in_at
        return updates

    stored = update_profile_if_unchanged(service.client, current_user.id, build)
    if stored is None:
        raise AppError(
            code="not_found",
            message="Profile not found",
            http_status=404,
        )
    return _preferences_response(outcome["merged"], outcome["opt_in_at"])


@router.patch("/onboarding", response_model=PreferencesResponse)
def complete_onboarding(
    body: OnboardingCompleteRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SupabaseServiceClient, Depends(get_supabase_client)],
) -> PreferencesResponse:
    invalid = [
        interest for interest in body.interests if interest not in VALID_ONBOARDING_INTERESTS
    ]
    if invalid:
        raise AppError(
            code="validation_error",
            message="Unsupported onboarding interest",
            http_status=422,
            details={"interests": invalid, "supported": sorted(VALID_ONBOARDING_INTERESTS)},
        )

    locale = _validate_locale(body.locale) if body.locale is not None else None
    outcome: dict[str, Any] = {}

    def build(row: dict[str, Any]) -> dict[str, Any]:
        raw_prefs = row.get("notif_prefs")
        merged = _merge_notif_prefs(raw_prefs, _normalize_notif_prefs(raw_prefs))
        merged["onboarding"] = {
            "interests": list(dict.fromkeys(body.interests)),
            "completed_at": datetime.now(UTC).isoformat(),
        }
        updates: dict[str, Any] = {"notif_prefs": merged}
        if locale is not None:
            updates["locale"] = locale
        outcome["merged"] = merged
        outcome["opt_in_at"] = row.get("whatsapp_opt_in_at")
        return updates

    stored = update_profile_if_unchanged(service.client, current_user.id, build)
    if stored is None:
        raise AppError(
            code="not_found",
            message="Profile not found",
            http_status=404,
        )
    return _preferences_response(outcome["merged"], outcome["opt_in_at"])


RECENTLY_VIEWED_MAX = 20


class WishlistItemOut(BaseModel):
    product_id: str
    slug: str
    name: str
    created_at: str


class WishlistResponse(BaseModel):
    items: list[WishlistItemOut]


class WishlistPutRequest(BaseModel):
    product_ids: list[str] = Field(default_factory=list, max_length=200)


class RecentlyViewedItemOut(BaseModel):
    product_id: str
    slug: str
    name: str
    viewed_at: str


class RecentlyViewedResponse(BaseModel):
    items: list[RecentlyViewedItemOut]


class RecentlyViewedPostRequest(BaseModel):
    product_id: str = Field(min_length=1)


@router.get(
    "/wishlist",
    response_model=WishlistResponse,
    dependencies=[Depends(_require_wishlist_flag)],
)
def get_wishlist(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SupabaseServiceClient, Depends(get_supabase_client)],
) -> WishlistResponse:
    client = _user_client(current_user)
    response = (
        client.table("user_wishlist")
        .select("product_id, created_at, products(id, slug, name)")
        .eq("user_id", current_user.id)
        .order("created_at", desc=True)
        .execute()
    )
    rows = _extract_data(response)
    items: list[WishlistItemOut] = []
    if isinstance(rows, list):
        for row in rows:
            if not isinstance(row, dict):
                continue
            product = row.get("products")
            if not isinstance(product, dict):
                continue
            items.append(
                WishlistItemOut(
                    product_id=str(product.get("id") or row.get("product_id")),
                    slug=str(product.get("slug") or ""),
                    name=str(product.get("name") or ""),
                    created_at=str(row.get("created_at") or ""),
                )
            )
    return WishlistResponse(items=items)


@router.put(
    "/wishlist",
    response_model=WishlistResponse,
    dependencies=[Depends(_require_wishlist_flag)],
)
def put_wishlist(
    body: WishlistPutRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SupabaseServiceClient, Depends(get_supabase_client)],
) -> WishlistResponse:
    """Replace wishlist with the provided product id set (deduped, order preserved)."""
    client = _user_client(current_user)
    seen: set[str] = set()
    product_ids: list[str] = []
    for raw in body.product_ids:
        pid = raw.strip()
        if not pid or pid in seen:
            continue
        seen.add(pid)
        product_ids.append(pid)

    client.table("user_wishlist").delete().eq("user_id", current_user.id).execute()
    if product_ids:
        client.table("user_wishlist").insert(
            [{"user_id": current_user.id, "product_id": pid} for pid in product_ids]
        ).execute()
    return get_wishlist(current_user, service)


@router.get("/recently-viewed", response_model=RecentlyViewedResponse)
def get_recently_viewed(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> RecentlyViewedResponse:
    client = _user_client(current_user)
    response = (
        client.table("user_recently_viewed")
        .select("product_id, viewed_at, products(id, slug, name)")
        .eq("user_id", current_user.id)
        .order("viewed_at", desc=True)
        .limit(RECENTLY_VIEWED_MAX)
        .execute()
    )
    rows = _extract_data(response)
    items: list[RecentlyViewedItemOut] = []
    if isinstance(rows, list):
        for row in rows:
            if not isinstance(row, dict):
                continue
            product = row.get("products")
            if not isinstance(product, dict):
                continue
            items.append(
                RecentlyViewedItemOut(
                    product_id=str(product.get("id") or row.get("product_id")),
                    slug=str(product.get("slug") or ""),
                    name=str(product.get("name") or ""),
                    viewed_at=str(row.get("viewed_at") or ""),
                )
            )
    return RecentlyViewedResponse(items=items)


@router.post("/recently-viewed", response_model=RecentlyViewedResponse)
def post_recently_viewed(
    body: RecentlyViewedPostRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> RecentlyViewedResponse:
    client = _user_client(current_user)
    product_id = body.product_id.strip()
    client.table("user_recently_viewed").upsert(
        {
            "user_id": current_user.id,
            "product_id": product_id,
            "viewed_at": datetime.now(UTC).isoformat(),
        },
        on_conflict="user_id,product_id",
    ).execute()

    # Cap to RECENTLY_VIEWED_MAX by deleting oldest beyond the window.
    listed = (
        client.table("user_recently_viewed")
        .select("product_id, viewed_at")
        .eq("user_id", current_user.id)
        .order("viewed_at", desc=True)
        .execute()
    )
    rows = _extract_data(listed)
    if isinstance(rows, list) and len(rows) > RECENTLY_VIEWED_MAX:
        drop_ids = [
            str(row["product_id"])
            for row in rows[RECENTLY_VIEWED_MAX:]
            if isinstance(row, dict) and row.get("product_id")
        ]
        if drop_ids:
            client.table("user_recently_viewed").delete().eq("user_id", current_user.id).in_(
                "product_id", drop_ids
            ).execute()

    return get_recently_viewed(current_user)
