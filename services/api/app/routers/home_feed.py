"""Public admin-governed home feed + ad impression/click beacon.

``GET /home/feed`` is cache-friendly: anonymous responses are identical for all
guests (``Cache-Control: public, s-maxage``) and memoised for a short TTL; a
bearer token only personalises the ``for_you`` section and switches the response
to ``private, no-store``.
"""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime
from typing import Annotated, Any

from app.core.auth import get_current_user
from app.core.ratelimit import bump_rate_counter, get_client_ip, raise_rate_limited
from app.core.ratelimit_policies import PUBLIC_DISCOVERY_READ, TELEMETRY_VIEWS
from app.core.ttl_cache import get_cached_json, set_cached_json
from app.deps import get_supabase_client
from app.errors import AppError
from app.services import busy_mode
from app.services.home_feed.models import AdEventBatch, AdEventResult, HomeFeedPage
from app.services.home_feed.resolver import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, build_feed_page
from app.services.home_feed.stream import (
    MAX_CURSOR_LENGTH,
    STREAM_DEFAULT_LIMIT,
    STREAM_MAX_LIMIT,
    HomeStreamPage,
    build_stream_page,
)
from app.services.offers.badges import listing_badges
from app.services.pilot_hide import ADS_FLASH_DEALS_FLAG, pilot_hide_enabled
from app.settings import get_settings
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.concurrency import run_in_threadpool

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/home", tags=["home-feed"])

FEED_CACHE_TTL_SECONDS = 30
FEED_CACHE_PREFIX = "home:feed:v1:"
#: Long-lived copy of each anonymous page. When the 30s entry expires we serve this
#: immediately and rebuild in the background, so no shopper waits on a cache miss.
FEED_STALE_PREFIX = "home:feed:stale:v1:"
FEED_STALE_TTL_SECONDS = 180  # staleness bound: a suspended listing lingers ≤ ~3 min + CDN 30s
STREAM_CACHE_PREFIX = "home:stream:v1:"
#: Ordered-stream snapshot shared by every cursor page (see services/home_feed/stream.py).
STREAM_SNAPSHOT_TTL_SECONDS = 60
SUPPORTED_LOCALES = frozenset({"en", "bem", "nya", "fr", "zh"})


#: One background rebuild in flight per process, whichever page it is for: a burst of
#: expired pages must not fan out into many parallel heavy builds. Others keep serving stale.
_REFRESH_SLOT = threading.Lock()


_BUILD_LOCKS: dict[str, threading.Lock] = {}
_BUILD_LOCKS_GUARD = threading.Lock()


def _build_lock(cache_key: str | None) -> threading.Lock:
    """One lock per anonymous page key (bounded: locale x page size x cursor)."""
    with _BUILD_LOCKS_GUARD:
        if len(_BUILD_LOCKS) > 512:
            _BUILD_LOCKS.clear()
        return _BUILD_LOCKS.setdefault(cache_key or "", threading.Lock())


def _store_feed_page(cache_key: str, page: HomeFeedPage) -> None:
    payload = page.model_dump(mode="json")
    set_cached_json(cache_key, payload, ttl_seconds=FEED_CACHE_TTL_SECONDS)
    if cache_key.endswith(":anon"):
        set_cached_json(
            f"{FEED_STALE_PREFIX}{cache_key.removeprefix(FEED_CACHE_PREFIX)}",
            payload,
            ttl_seconds=FEED_STALE_TTL_SECONDS,
        )


def _refresh_feed_in_background(cache_key: str, build: Any) -> None:
    """Rebuild one anonymous page off-request; at most one rebuild in flight per process."""
    if not _REFRESH_SLOT.acquire(blocking=False):
        return

    def _run() -> None:
        try:
            _store_feed_page(cache_key, build())
        except Exception:  # noqa: BLE001 — stale copy keeps serving; next request retries.
            logger.warning("home feed background refresh failed", exc_info=True)
        finally:
            _REFRESH_SLOT.release()

    try:
        threading.Thread(target=_run, name="home-feed-refresh", daemon=True).start()
    except Exception:
        _REFRESH_SLOT.release()
        raise


async def _optional_user_id(request: Request) -> str | None:
    authorization = request.headers.get("Authorization")
    if not authorization or not authorization.startswith("Bearer "):
        return None
    try:
        user = await get_current_user(request, get_settings())
    except AppError:
        return None
    return user.id


def _rate_limit(request: Request, client: Any, *, scope: str, limit: int, window: Any) -> None:
    try:
        allowed, retry_after = bump_rate_counter(
            scope=scope,
            key=get_client_ip(request),
            window=window,
            limit=limit,
            client=client,
        )
    except Exception:  # noqa: BLE001 — read/telemetry paths fail open on limiter outage.
        logger.debug("home feed rate-limit check failed (allowing)", exc_info=True)
        return
    if not allowed:
        raise_rate_limited(
            retry_after=retry_after,
            message_key="home.errors.rate_limited",
            message="Too many home feed requests",
        )


def _attach_offer_badges(client: Any, listings: list[Any]) -> None:
    """W8: offer pills on feed / stream cards, server-side (no-op when flag off).

    Attached before the page is cached, so a cached page carries badges at most
    ``FEED_CACHE_TTL_SECONDS`` stale; checkout re-prices from live offers anyway.
    """
    if not listings:
        return
    badges = listing_badges(client, [listing.id for listing in listings])
    if not badges:
        return
    for listing in listings:
        listing.offer_badge = badges.get(str(listing.id).lower())


@router.get("/feed", response_model=HomeFeedPage)
async def home_feed(
    request: Request,
    response: Response,
    supabase: Annotated[Any, Depends(get_supabase_client)],
    cursor: Annotated[str | None, Query(max_length=16)] = None,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    locale: Annotated[str, Query(max_length=8)] = "en",
) -> HomeFeedPage:
    # Every call below is blocking I/O (Supabase RPC, Upstash HTTP): run them in the
    # threadpool so one slow request cannot stall the whole event loop.
    await run_in_threadpool(
        _rate_limit,
        request,
        supabase.client,
        scope=PUBLIC_DISCOVERY_READ.scope,
        limit=PUBLIC_DISCOVERY_READ.limit,
        window=PUBLIC_DISCOVERY_READ.window,
    )
    safe_locale = locale if locale in SUPPORTED_LOCALES else "en"
    user_id = await _optional_user_id(request)
    if user_id is not None and await run_in_threadpool(
        busy_mode.feature_paused, supabase, busy_mode.Feature.PERSONALISED_FEED
    ):
        # Busy mode (lean+): serve everyone the cached guest feed.
        user_id = None
    cache_key: str | None = None
    if user_id is None:
        cache_key = f"{FEED_CACHE_PREFIX}{safe_locale}:{page_size}:{cursor or '0'}:anon"
    elif cursor is not None:
        cache_key = f"{FEED_CACHE_PREFIX}{safe_locale}:{page_size}:{cursor}:uid:{user_id}"

    if cache_key is not None:
        cached = await run_in_threadpool(get_cached_json, cache_key)
        if isinstance(cached, dict):
            try:
                page = HomeFeedPage.model_validate(cached)
                if user_id is None:
                    response.headers["Cache-Control"] = (
                        f"public, s-maxage={FEED_CACHE_TTL_SECONDS}, stale-while-revalidate=60"
                    )
                else:
                    response.headers["Cache-Control"] = "private, no-store"
                return page
            except Exception:
                pass

    def _build() -> HomeFeedPage:
        include_ads = pilot_hide_enabled(supabase, ADS_FLASH_DEALS_FLAG)
        built = build_feed_page(
            supabase.client,
            cursor=cursor,
            page_size=page_size,
            locale=safe_locale,
            user_id=user_id,
            now=datetime.now(UTC),
            include_ads=include_ads,
        )
        _attach_offer_badges(
            supabase.client,
            [listing for section in built.sections for listing in section.listings],
        )
        return built

    if cache_key is not None and user_id is None:
        stale_key = f"{FEED_STALE_PREFIX}{cache_key.removeprefix(FEED_CACHE_PREFIX)}"
        stale = await run_in_threadpool(get_cached_json, stale_key)
        if isinstance(stale, dict):
            try:
                stale_page = HomeFeedPage.model_validate(stale)
            except Exception:  # noqa: BLE001 — unreadable stale copy: build synchronously.
                stale_page = None
            if stale_page is not None:
                _refresh_feed_in_background(cache_key, _build)
                response.headers["Cache-Control"] = (
                    f"public, s-maxage={FEED_CACHE_TTL_SECONDS}, stale-while-revalidate=60"
                )
                return stale_page

    def _build_once(key: str) -> HomeFeedPage:
        # Cold-cache herd guard: concurrent misses for the same anonymous page wait for one
        # build and then read its result, instead of each running the heavy build.
        with _build_lock(key):
            cached_now = get_cached_json(key)
            if isinstance(cached_now, dict):
                try:
                    return HomeFeedPage.model_validate(cached_now)
                except Exception:  # noqa: BLE001 - unreadable entry: build below.
                    pass
            built_page = _build()
            _store_feed_page(key, built_page)  # store inside the lock for waiters
            return built_page

    try:
        # Blocking Supabase calls: keep them off the event loop.
        if cache_key is not None and user_id is None:
            page = await run_in_threadpool(_build_once, cache_key)
        else:
            page = await run_in_threadpool(_build)
    except ValueError as exc:
        raise AppError(
            code="validation_error", message="Invalid feed cursor", http_status=422
        ) from exc

    if cache_key is not None:
        await run_in_threadpool(_store_feed_page, cache_key, page)
    if user_id is None:
        response.headers["Cache-Control"] = (
            f"public, s-maxage={FEED_CACHE_TTL_SECONDS}, stale-while-revalidate=60"
        )
    else:
        response.headers["Cache-Control"] = "private, no-store"
    return page


@router.get("/stream", response_model=HomeStreamPage)
def home_stream(
    request: Request,
    response: Response,
    supabase: Annotated[Any, Depends(get_supabase_client)],
    cursor: Annotated[str | None, Query(max_length=MAX_CURSOR_LENGTH)] = None,
    limit: Annotated[int, Query(ge=1, le=STREAM_MAX_LIMIT)] = STREAM_DEFAULT_LIMIT,
) -> HomeStreamPage:
    """Cursor-paginated "Popular now" listings that follow the home sections.

    Identical for every shopper (no personalisation), so it is publicly
    cacheable. A bad cursor is a 400 and never restarts the stream.
    """
    _rate_limit(
        request,
        supabase.client,
        scope=PUBLIC_DISCOVERY_READ.scope,
        limit=PUBLIC_DISCOVERY_READ.limit,
        window=PUBLIC_DISCOVERY_READ.window,
    )
    cache_key = f"{STREAM_CACHE_PREFIX}{limit}:{cursor or '0'}"
    cache_control = f"public, s-maxage={FEED_CACHE_TTL_SECONDS}, stale-while-revalidate=60"
    cached = get_cached_json(cache_key)
    if isinstance(cached, dict):
        try:
            page = HomeStreamPage.model_validate(cached)
            response.headers["Cache-Control"] = cache_control
            return page
        except Exception:
            pass
    page = build_stream_page(
        supabase.client,
        cursor=cursor,
        limit=limit,
        snapshot_ttl_seconds=STREAM_SNAPSHOT_TTL_SECONDS,
    )
    _attach_offer_badges(supabase.client, list(page.items))
    set_cached_json(cache_key, page.model_dump(mode="json"), ttl_seconds=FEED_CACHE_TTL_SECONDS)
    response.headers["Cache-Control"] = cache_control
    return page


@router.post("/ads/events", response_model=AdEventResult)
async def record_ad_events(
    request: Request,
    body: AdEventBatch,
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> AdEventResult:
    """Aggregate impressions/clicks per placement per day (live placements only)."""
    _rate_limit(
        request,
        supabase.client,
        scope=TELEMETRY_VIEWS.scope,
        limit=TELEMETRY_VIEWS.limit,
        window=TELEMETRY_VIEWS.window,
    )
    counts: dict[str, list[int]] = {}
    for event in body.events:
        bucket = counts.setdefault(event.placement_id, [0, 0])
        if event.kind == "impression":
            bucket[0] = min(bucket[0] + 1, 50)
        else:
            bucket[1] = min(bucket[1] + 1, 20)

    day = datetime.now(UTC).date().isoformat()
    accepted = 0
    dropped = 0
    for placement_id, (impressions, clicks) in counts.items():
        try:
            result = supabase.client.rpc(
                "record_ad_placement_events",
                {
                    "p_placement_id": placement_id,
                    "p_day": day,
                    "p_impressions": impressions,
                    "p_clicks": clicks,
                },
            ).execute()
            if getattr(result, "data", 0) == 1:
                accepted += 1
            else:
                dropped += 1
        except Exception:  # noqa: BLE001 — telemetry is fire-and-forget.
            logger.debug("ad event record failed", exc_info=True)
            dropped += 1
    return AdEventResult(accepted=accepted, dropped=dropped)
