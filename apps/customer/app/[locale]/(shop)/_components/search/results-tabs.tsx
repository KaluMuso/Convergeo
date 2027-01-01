"use client";

import { searchSessionHeaders } from "@vergeo/analytics/search-session";
import { formatK } from "@vergeo/i18n";
import { Badge } from "@vergeo/ui/src/badge";
import { CloudinaryImageStatic } from "@vergeo/ui/src/media/cloudinary-image-static";
import { ProductCard } from "@vergeo/ui/src/product-card";
import { Tabs } from "@vergeo/ui/src/tabs";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { offerBadgeLabel, type OfferBadge, type OfferBadgeLabels } from "../offers/offer-badge";
import { CardLinkPending } from "../plp/card-link-pending";
import { useLocalWishlist } from "../plp/use-local-wishlist";
import {
  ProgressiveLoadControls,
  type ProgressiveLoadControlsLabels,
} from "../progressive-load/progressive-load-controls";
import { useProgressiveLoad } from "../progressive-load/use-progressive-load";

import { appendSearchFiltersToApiParams, type SearchFilterState } from "./search-filters";
import {
  SEARCH_KINDS,
  searchTabKinds,
  type SearchKind,
  type SearchKindFilter,
} from "./search-kinds";
import { searchResultHref } from "./search-result-href";

export type { SearchKind, SearchKindFilter };
export { SEARCH_KINDS, searchTabKinds };

export type SearchHit = {
  id: string;
  entity_kind: string;
  entity_id: string;
  title: string;
  body: string | null;
  category_path: string | null;
  price_min_ngwee: number | null;
  price_max_ngwee: number | null;
  lat: number | null;
  lng: number | null;
  locale_terms: string[] | null;
  boost_signals: Record<string, unknown>;
  rrf_score: number;
  /** Public route slug (product/vendor/event) when resolved by the search API. */
  slug?: string | null;
  /** Great-circle km from the searcher when a location is supplied; null otherwise. */
  distance_km?: number | null;
  /** Whether any branch of the vendor is open now; null when hours unknown. */
  is_open_now?: boolean | null;
  /** W8 live offer on this product / listing (flag `bundles`), from the API. */
  offer_badge?: OfferBadge | null;
  /** Cloudinary public id of the hit's first image, resolved by the search API. */
  image_public_id?: string | null;
};

export type SearchFacetBucket = {
  value: string;
  count: number;
};

export type SearchFacets = {
  categories: SearchFacetBucket[];
  price: SearchFacetBucket[];
};

export type SearchKindTotals = {
  all: number;
  products: number;
  services: number;
  events: number;
  vendors: number;
};

export type SearchResponse = {
  query: string;
  expanded_query: string;
  page: number;
  page_size: number;
  total: number;
  results: SearchHit[];
  degraded: boolean;
  facets?: SearchFacets | null;
  kind_totals?: SearchKindTotals | null;
};

export type TabCounts = Record<SearchKindFilter, number>;

export type ResultsTabsLabels = ProgressiveLoadControlsLabels & {
  ariaLabel: string;
  all: string;
  products: string;
  services: string;
  events: string;
  vendors: string;
  count: string;
  resultsCount: string;
  degraded: string;
  priceFrom: string;
  category: string;
  /** "{km} km away" — shown only when the searcher shared a location. */
  distanceAway: string;
  openNow: string;
  closedNow: string;
  /** Honest fallback when search hits omit vendor (never invent a shop name). */
  marketplaceListing: string;
  productGridAria: string;
  wishlist: string;
  wishlistRemove: string;
  mediaEmpty: string;
  noReviews: string;
  reviewCount: string;
  /** catalog.offers.badge.* — W8 offer pill on product cards. */
  offerBadge?: OfferBadgeLabels;
  /** Category display names by path (from GET /categories); the hit's slug is only the fallback. */
  categoryNames?: Record<string, string>;
};

export type ResultsTabsProps = {
  locale: string;
  query: string;
  activeKind: SearchKindFilter;
  page: number;
  response: SearchResponse;
  tabCounts: TabCounts;
  /** Tabs to leave out (a closed pilot vertical, for example services or events). */
  hiddenKinds?: readonly SearchKindFilter[];
  labels: ResultsTabsLabels;
  /** API origin for client page appends (same base as SSR). */
  apiBaseUrl: string;
  /** Product filters (price/category) — forwarded to progressive load requests. */
  filterState?: SearchFilterState;
  /** Searcher location — forwarded to progressive load so page 2+ keeps proximity ranking. */
  userLat?: number | null;
  userLng?: number | null;
};

function tabLabel(labels: ResultsTabsLabels, kind: SearchKindFilter, count: number): string {
  const nameMap: Record<SearchKindFilter, string> = {
    all: labels.all,
    products: labels.products,
    services: labels.services,
    events: labels.events,
    vendors: labels.vendors,
  };
  return labels.count.replaceAll("{label}", nameMap[kind]).replaceAll("{count}", String(count));
}

function readImagePublicId(hit: SearchHit): string | null {
  if (typeof hit.image_public_id === "string" && hit.image_public_id.trim()) {
    return hit.image_public_id;
  }
  const signals = hit.boost_signals;
  const candidates = ["image_public_id", "public_id", "thumbnail_public_id"];
  for (const key of candidates) {
    const value = signals[key];
    if (typeof value === "string" && value.trim()) {
      return value;
    }
  }
  return null;
}

function formatCategoryLabel(
  categoryPath: string | null,
  names?: Record<string, string>,
): string | null {
  if (!categoryPath) {
    return null;
  }
  const leaf = categoryPath.split("/").filter(Boolean).at(-1);
  if (!leaf) {
    return null;
  }
  const known = names?.[categoryPath] ?? names?.[leaf];
  if (known) {
    return known;
  }
  const words = leaf.replace(/-/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** "3.2 km away" under 10 km, "18 km away" beyond — from a hit's distance_km. */
function distanceLabel(hit: SearchHit, labels: ResultsTabsLabels): string | null {
  const km = hit.distance_km;
  if (km == null || !Number.isFinite(km)) {
    return null;
  }
  const value = km < 10 ? km.toFixed(1) : String(Math.round(km));
  return labels.distanceAway.replaceAll("{km}", value);
}

function openNowLabel(hit: SearchHit, labels: ResultsTabsLabels): string | null {
  // Opening hours belong to shops; on a product or listing "Closed" reads as "not for sale".
  if (hit.entity_kind !== "vendor" && hit.entity_kind !== "shop") {
    return null;
  }
  if (hit.is_open_now === true) {
    return labels.openNow;
  }
  if (hit.is_open_now === false) {
    return labels.closedNow;
  }
  return null;
}

function SearchResultRow({
  hit,
  locale,
  labels,
}: {
  hit: SearchHit;
  locale: string;
  labels: ResultsTabsLabels;
}) {
  const imagePublicId = readImagePublicId(hit);
  const href = searchResultHref(locale, hit);
  const category = formatCategoryLabel(hit.category_path, labels.categoryNames);
  const priceNgwee = hit.price_min_ngwee ?? hit.price_max_ngwee;
  const distance = distanceLabel(hit, labels);
  const openStatus = openNowLabel(hit, labels);

  return (
    <article
      className="flex gap-3 rounded-lg border border-border bg-surface p-2.5 transition-opacity has-[[data-link-pending]]:opacity-60"
      data-testid="search-result-row"
    >
      {imagePublicId ? (
        <Link
          href={href}
          aria-label={hit.title}
          className="relative block h-[4.5rem] w-[4.5rem] shrink-0 overflow-hidden rounded-md sm:h-20 sm:w-20"
        >
          <CloudinaryImageStatic
            publicId={imagePublicId}
            alt=""
            width={720}
            sizes="80px"
            className="h-full w-full object-cover"
          />
        </Link>
      ) : null}
      <div className="min-w-0 flex-1">
        <h3 className="truncate font-medium text-text">
          <Link
            href={href}
            className="hover:text-primary focus-visible:outline-none focus-visible:shadow-focusRing"
          >
            {hit.title}
            <CardLinkPending />
          </Link>
        </h3>
        {hit.body ? <p className="mt-1 line-clamp-2 text-sm text-text-2">{hit.body}</p> : null}
        {category ? (
          <p className="mt-1 text-xs text-text-3">
            {labels.category.replaceAll("{category}", category)}
          </p>
        ) : null}
        {priceNgwee != null ? (
          <p className="mt-1 text-sm font-medium text-text">
            {labels.priceFrom.replaceAll("{price}", formatK(priceNgwee))}
          </p>
        ) : null}
        {distance ? (
          <p className="mt-1 text-xs font-medium text-primary" data-testid="search-result-distance">
            {distance}
          </p>
        ) : null}
        {openStatus ? (
          <p className="mt-1 text-xs text-text-3" data-testid="search-result-open-now">
            {openStatus}
          </p>
        ) : null}
      </div>
    </article>
  );
}

/** Exported for focused unit testing (results-tabs.test.tsx) — not used outside this module otherwise. */
export function SearchProductCard({
  hit,
  locale,
  labels,
}: {
  hit: SearchHit;
  locale: string;
  labels: ResultsTabsLabels;
}) {
  const imagePublicId = readImagePublicId(hit);
  const href = searchResultHref(locale, hit);
  // Never coerce an absent price to 0 — a product with no eligible offer
  // right now must render with no price line (ProductCard already handles
  // `ngwee: null`), not a fabricated K0.00 (E2E run #52, RC-4).
  const priceNgwee = hit.price_min_ngwee ?? hit.price_max_ngwee;
  const category = formatCategoryLabel(hit.category_path, labels.categoryNames);
  const distance = distanceLabel(hit, labels);
  const openStatus = openNowLabel(hit, labels);
  const slug = typeof hit.slug === "string" && hit.slug.trim() ? hit.slug : null;
  const { isWishlisted, toggleWishlist, enabled } = useLocalWishlist(
    slug,
    hit.entity_kind === "product" ? hit.entity_id : undefined,
  );
  const wishlistLabel = isWishlisted ? labels.wishlistRemove : labels.wishlist;
  const offerLabel =
    hit.offer_badge && labels.offerBadge
      ? offerBadgeLabel(hit.offer_badge, labels.offerBadge)
      : null;
  const [wishlistStatusAnnouncement, setWishlistStatusAnnouncement] = useState("");
  const wishlistMountedRef = useRef(false);

  useEffect(() => {
    if (!wishlistMountedRef.current) {
      wishlistMountedRef.current = true;
      return;
    }
    setWishlistStatusAnnouncement(wishlistLabel);
  }, [isWishlisted, wishlistLabel]);

  const card = (
    <ProductCard
      title={hit.title}
      vendorLabel={category ?? labels.marketplaceListing}
      ngwee={priceNgwee}
      rating={0}
      reviewCount={0}
      noReviewsLabel={labels.noReviews}
      reviewCountLabel={labels.reviewCount}
      quickAddLabel=""
      wishlistLabel={wishlistLabel}
      wishlistStatusAnnouncement={wishlistStatusAnnouncement}
      density="compact"
      mediaEmptyLabel={labels.mediaEmpty}
      isWishlisted={isWishlisted}
      onWishlistToggle={enabled ? toggleWishlist : undefined}
      badge={offerLabel ? <Badge variant="promotion" label={offerLabel} /> : undefined}
      media={
        imagePublicId ? (
          <CloudinaryImageStatic
            publicId={imagePublicId}
            alt={hit.title}
            width={360}
            ratio="1/1"
            sizes="(max-width: 360px) 50vw, 25vw"
            className="h-full w-full object-cover"
          />
        ) : undefined
      }
    />
  );

  // Stretched link sibling — keeps wishlist control out of the anchor.
  return (
    <div
      className="relative min-w-0 transition-opacity has-[[data-link-pending]]:opacity-60"
      data-testid="search-product-card"
    >
      {card}
      {distance ? (
        <span
          className="pointer-events-none absolute left-1.5 top-1.5 z-[2] rounded-full bg-panel/85 px-2 py-0.5 text-[0.7rem] font-medium text-panel-text"
          data-testid="search-result-distance"
        >
          {distance}
        </span>
      ) : null}
      {openStatus ? (
        <span
          className="pointer-events-none absolute right-1.5 top-1.5 z-[2] rounded-full bg-panel/85 px-2 py-0.5 text-[0.7rem] font-medium text-panel-text"
          data-testid="search-result-open-now"
        >
          {openStatus}
        </span>
      ) : null}
      <Link
        href={href}
        className="absolute inset-0 z-[1] rounded-lg focus-visible:outline-none focus-visible:shadow-focusRing"
        aria-label={hit.title}
        data-testid="search-product-card-link"
      >
        <CardLinkPending />
      </Link>
    </div>
  );
}

/** A listing of a catalogue product is shown as that product's card. */
function isProductCardHit(hit: SearchHit): boolean {
  return hit.entity_kind === "product" || (hit.entity_kind === "listing" && Boolean(hit.slug));
}

function ResultsList({
  hits,
  locale,
  labels,
  preferProductGrid,
}: {
  hits: SearchHit[];
  locale: string;
  labels: ResultsTabsLabels;
  preferProductGrid: boolean;
}) {
  if (hits.length === 0) {
    return null;
  }

  const productHits = hits.filter(isProductCardHit);
  const otherHits = hits.filter((hit) => !isProductCardHit(hit));
  const showProductGrid = preferProductGrid || productHits.length > 0;

  return (
    <div className="space-y-3" data-testid="search-results-list">
      {showProductGrid && productHits.length > 0 ? (
        <ul
          className="grid list-none grid-cols-2 gap-2 p-0 sm:gap-3 md:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 2xl:grid-cols-6"
          data-testid="search-product-grid"
          aria-label={labels.productGridAria}
        >
          {productHits.map((hit) => (
            <li key={hit.id} className="min-w-0">
              <SearchProductCard hit={hit} locale={locale} labels={labels} />
            </li>
          ))}
        </ul>
      ) : null}

      {otherHits.length > 0 || (!showProductGrid && hits.length > 0) ? (
        <ul className="space-y-2.5 p-0">
          {(showProductGrid ? otherHits : hits).map((hit) => (
            <li key={hit.id}>
              <SearchResultRow hit={hit} locale={locale} labels={labels} />
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function nextPageCursor(response: SearchResponse): string | null {
  if (response.page * response.page_size < response.total) {
    return String(response.page + 1);
  }
  return null;
}

const NO_HIDDEN_KINDS: readonly SearchKindFilter[] = [];

export function ResultsTabs({
  locale,
  query,
  activeKind,
  page,
  response,
  tabCounts,
  hiddenKinds = NO_HIDDEN_KINDS,
  labels,
  apiBaseUrl,
  filterState = {},
  userLat = null,
  userLng = null,
}: ResultsTabsProps) {
  const router = useRouter();
  const searchParams = useSearchParams();

  const filterKey = JSON.stringify(filterState);
  const resetKey = `${locale}|${query}|${activeKind}|${page}|${response.page_size}|${response.total}|${filterKey}`;

  const fetchPage = useCallback(
    async (cursor: string, signal: AbortSignal) => {
      const params = new URLSearchParams({
        q: query,
        page: cursor,
        page_size: String(response.page_size),
      });
      if (activeKind !== "all") {
        params.set("kind", activeKind);
      }
      appendSearchFiltersToApiParams(params, filterState);
      if (userLat != null && userLng != null) {
        params.set("lat", String(userLat));
        params.set("lng", String(userLng));
      }
      const res = await fetch(`${apiBaseUrl}/search?${params.toString()}`, {
        signal,
        headers: searchSessionHeaders(),
      });
      if (!res.ok) {
        throw new Error(`Search load failed (${res.status})`);
      }
      const body = (await res.json()) as SearchResponse;
      const hiddenEntities = new Set(hiddenKinds.map((kind) => kind.replace(/s$/, "")));
      return {
        items: body.results.filter((hit) => !hiddenEntities.has(hit.entity_kind)),
        nextCursor: nextPageCursor(body),
      };
    },
    [activeKind, apiBaseUrl, filterState, hiddenKinds, query, response.page_size, userLat, userLng],
  );

  const { items, status, hasMore, lastAppendedCount, hasLoadedMore, loadMore, sentinelRef } =
    useProgressiveLoad<SearchHit>({
      initialItems: response.results,
      initialCursor: nextPageCursor(response),
      resetKey,
      fetchPage,
    });

  const navigateWithKind = useCallback(
    (kind: SearchKindFilter) => {
      const params = new URLSearchParams(searchParams.toString());
      params.set("q", query);
      // Tab change resets pagination / progressive cursor via full navigation.
      params.delete("page");
      if (kind === "all") {
        params.delete("kind");
      } else {
        params.set("kind", kind);
      }
      router.push(`/${locale}/search?${params.toString()}`);
    },
    [locale, query, router, searchParams],
  );

  const controlLabels: ProgressiveLoadControlsLabels = useMemo(
    () => ({
      loadMore: labels.loadMore,
      loading: labels.loading,
      moreLoaded: labels.moreLoaded,
      endOfResults: labels.endOfResults,
      loadError: labels.loadError,
      retry: labels.retry,
    }),
    [labels],
  );

  const tabItems = useMemo(() => {
    const kinds = searchTabKinds().filter((kind) => !hiddenKinds.includes(kind));
    return kinds.map((kind) => ({
      key: kind,
      label: (
        <span data-testid={`search-tab-${kind}`}>
          {tabLabel(labels, kind, tabCounts[kind] ?? 0)}
        </span>
      ),
      panel: (
        <div className="space-y-4">
          <p className="text-sm text-text-2" aria-live="polite" data-testid="search-results-count">
            {labels.resultsCount}
          </p>
          {response.degraded ? <p className="text-xs text-text-3">{labels.degraded}</p> : null}
          <ResultsList
            hits={items}
            locale={locale}
            labels={labels}
            preferProductGrid={activeKind === "products" || activeKind === "all"}
          />
          <ProgressiveLoadControls
            status={status}
            hasMore={hasMore}
            lastAppendedCount={lastAppendedCount}
            labels={controlLabels}
            onLoadMore={loadMore}
            sentinelRef={sentinelRef}
            hasLoadedMore={hasLoadedMore}
            testIdPrefix="search"
          />
        </div>
      ),
    }));
  }, [
    activeKind,
    controlLabels,
    hasLoadedMore,
    hasMore,
    items,
    labels,
    lastAppendedCount,
    loadMore,
    locale,
    response.degraded,
    sentinelRef,
    status,
    tabCounts,
    hiddenKinds,
  ]);

  return (
    <Tabs
      ariaLabel={labels.ariaLabel}
      value={activeKind}
      onValueChange={(key) => navigateWithKind(key as SearchKindFilter)}
      items={tabItems}
      tabListClassName="scrollbar-none"
    />
  );
}
