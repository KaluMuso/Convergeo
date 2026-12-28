import { createApiClient } from "@vergeo/config";
import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { PageHeader } from "@vergeo/ui/src/page-header";
import { buildCanonicalAlternates, buildLocaleCanonical } from "@vergeo/ui/src/seo/json-ld";
import { buildSocialMetadata } from "@vergeo/ui/src/seo/metadata";
import dynamic from "next/dynamic";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";

import { getApiBaseUrl, resolveApiBaseUrl } from "../../../../lib/api-base-url";
import { fetchPilotHideConfig } from "../../../../lib/pilot-hide-config";
import { getStorefrontAvailability } from "../../../../lib/storefront-availability";
import { BackToTop } from "../_components/back-to-top";
import { BrowseDiscoveryChips } from "../_components/browse-discovery-chips";
import { fetchCategoriesResult, type CategoryRow } from "../_components/merch-data";
import { buildOfferBadgeLabels } from "../_components/offers/offer-badge";
import { buildTopCategorySuggestions } from "../_components/search/category-suggestions";
import { NearMeToggle } from "../_components/search/near-me-toggle";
import { PopularSearches } from "../_components/search/popular-searches";
import { RecentSearches } from "../_components/search/recent-searches";
import {
  ResultsTabs,
  type SearchKindTotals,
  type SearchResponse,
  type TabCounts,
} from "../_components/search/results-tabs";
import { SaveSearchButton } from "../_components/search/save-search-button";
import { SearchAnalytics } from "../_components/search/search-analytics";
import { SearchAppliedFilterBar } from "../_components/search/search-applied-filter-bar";
import { isPilotSearchCategoryVisible } from "../_components/search/search-category-visibility";
import {
  appendSearchFiltersToApiParams,
  decodeSearchFilters,
  encodeSearchFilters,
  type SearchFilterState,
} from "../_components/search/search-filters";
import { SearchInput } from "../_components/search/search-input";
import { SearchMobileFilterDrawer } from "../_components/search/search-mobile-filter-drawer";
import { SearchResultsSkeleton } from "../_components/search/search-results-skeleton";
import { SearchUnavailablePanel } from "../_components/search/search-unavailable-panel";
import {
  normalizeSearchQuery,
  parseSearchKind,
  parseSearchPage,
  resolveSearchPageView,
} from "../_components/search/search-view";
import { withVisibleResults } from "../_components/search/visible-results";
import { ZeroResults } from "../_components/search/zero-results";

import type { SearchKind, SearchKindFilter } from "../_components/search/search-kinds";
import type { Metadata } from "next";

import { CustomerRouteShell } from "@/components/customer-route-shell";

const SearchFilterPanel = dynamic(
  () => import("../_components/search/search-filter-panel").then((mod) => mod.SearchFilterPanel),
  {
    loading: () => (
      <div
        className="hidden min-h-48 rounded-lg border border-border bg-surface lg:block"
        aria-hidden
      />
    ),
  },
);

type PageProps = {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{
    q?: string;
    kind?: string;
    page?: string;
    min_price?: string;
    max_price?: string;
    category_path?: string;
    lat?: string;
    lng?: string;
  }>;
};

/** Parse a URL coordinate, bounded to valid lat/lng; null if absent or out of range. */
function parseCoord(raw: string | undefined, bound: number): number | null {
  if (raw == null || raw.trim() === "") {
    return null;
  }
  const value = Number(raw);
  if (!Number.isFinite(value) || Math.abs(value) > bound) {
    return null;
  }
  return value;
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

async function fetchSearch(params: {
  q: string;
  kind?: SearchKind;
  page?: number;
  pageSize?: number;
  filters?: SearchFilterState;
  lat?: number | null;
  lng?: number | null;
  /** When true, one /search call returns tab totals (replaces 5 count fan-out). */
  includeKindTotals?: boolean;
}): Promise<SearchResponse | null> {
  const baseUrl = resolveApiBaseUrl();
  if (!baseUrl) {
    return null;
  }
  const client = createApiClient({ baseUrl });
  const searchParams = new URLSearchParams({
    q: params.q,
    page: String(params.page ?? 1),
    page_size: String(params.pageSize ?? 20),
  });
  if (params.kind) {
    searchParams.set("kind", params.kind);
  }
  if (params.includeKindTotals) {
    searchParams.set("include_kind_totals", "true");
  }
  if (params.filters) {
    appendSearchFiltersToApiParams(searchParams, params.filters);
  }
  if (params.lat != null && params.lng != null) {
    searchParams.set("lat", String(params.lat));
    searchParams.set("lng", String(params.lng));
  }

  try {
    return await client.request<SearchResponse>(`/search?${searchParams.toString()}`);
  } catch {
    return null;
  }
}

function buildSearchCategoryOptions(categories: CategoryRow[]) {
  return categories
    .filter((row) => !row.prohibited)
    .sort((left, right) => left.position - right.position)
    .map((row) => ({
      path: row.path || row.slug,
      label: row.name,
    }));
}

function buildCategoryLabelMap(
  options: Array<{ path: string; label: string }>,
): Record<string, string> {
  return Object.fromEntries(options.map((option) => [option.path, option.label]));
}

/** Zeroes the closed verticals and takes their hits out of the "all" total. */
function withoutHiddenKinds(counts: TabCounts, hidden: readonly SearchKindFilter[]): TabCounts {
  const next = { ...counts };
  for (const kind of hidden) {
    next.all = Math.max(0, next.all - next[kind]);
    next[kind] = 0;
  }
  return next;
}

function kindTotalsToTabCounts(totals: SearchKindTotals): TabCounts {
  return {
    all: totals.all,
    products: totals.products,
    services: totals.services,
    events: totals.events,
    vendors: totals.vendors,
  };
}

export async function generateMetadata({ params, searchParams }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const { q } = await searchParams;
  const trimmed = q?.trim();
  const searchMessages = await loadNamespace(locale as Locale, "search");
  const t = createTranslator({
    locale,
    messages: { search: searchMessages },
    namespace: "search",
  }) as (key: string, values?: Record<string, string | number>) => string;

  const title = trimmed ? `${t("title")} — ${trimmed}` : t("title");
  const description = trimmed
    ? t("meta.descriptionWithQuery", { query: trimmed })
    : t("meta.description");
  const canonicalPath = buildLocaleCanonical(locale, "search");

  return {
    title,
    description,
    alternates: buildCanonicalAlternates(locale, "search"),
    ...buildSocialMetadata({
      title,
      description,
      locale,
      url: canonicalPath,
    }),
    // Parameterised search results must not enter the organic index.
    robots: {
      index: false,
      follow: false,
    },
  };
}

export default async function SearchPage({ params, searchParams }: PageProps) {
  const { locale } = await params;
  const resolvedSearchParams = await searchParams;
  const { q, kind: kindParam, page: pageParam } = resolvedSearchParams;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const pilotHide = await fetchPilotHideConfig();
  const availability = await getStorefrontAvailability();
  const baseMessages = await getMessages();
  const [searchMessages, catalogMessages, navMessages] = await Promise.all([
    loadNamespace(locale as Locale, "search"),
    loadNamespace(locale as Locale, "catalog"),
    loadNamespace(locale as Locale, "nav"),
  ]);
  const messages = {
    ...baseMessages,
    search: searchMessages,
    catalog: catalogMessages,
    nav: navMessages,
  } as AbstractIntlMessages;
  const t = createTranslator({ locale, messages, namespace: "search" }) as {
    (key: string, values?: Record<string, string | number>): string;
    /**
     * Literal ICU template, placeholders intact. Tab/filter/result labels are
     * interpolated inside client components, and `t()` cannot format a message
     * whose values are not known yet — it falls back to the bare key path.
     */
    raw: (key: string) => string;
  };
  const tCatalog = createTranslator({ locale, messages, namespace: "catalog" });
  const tNav = createTranslator({ locale, messages, namespace: "nav" });

  const normalized = normalizeSearchQuery(q);
  // Closed pilot verticals: their tab, their kind filter and their hits all disappear.
  const hiddenKinds: SearchKindFilter[] = [
    ...(availability.services ? [] : (["services"] as const)),
    ...(availability.events ? [] : (["events"] as const)),
  ];
  const requestedKind = parseSearchKind(kindParam);
  const activeKind = hiddenKinds.includes(requestedKind) ? "all" : requestedKind;
  const page = parseSearchPage(pageParam);
  const query = normalized.status === "ok" ? normalized.query : "";
  const filterParams = new URLSearchParams();
  for (const [key, value] of Object.entries(resolvedSearchParams)) {
    if (typeof value === "string" && value.length > 0) {
      filterParams.set(key, value);
    }
  }
  const filterState = decodeSearchFilters(filterParams);
  const userLat = parseCoord(resolvedSearchParams.lat, 90);
  const userLng = parseCoord(resolvedSearchParams.lng, 180);
  const showCategoryFilters =
    activeKind === "all" ||
    activeKind === "products" ||
    activeKind === "services" ||
    activeKind === "events" ||
    activeKind === "vendors";
  const showPriceFilters = activeKind === "all" || activeKind === "products";

  // Neither needs the other, so the page waits once. One search request carries the
  // tab totals too (include_kind_totals).
  const [categoriesResult, searchResponse] = await Promise.all([
    fetchCategoriesResult(),
    normalized.status === "ok"
      ? fetchSearch({
          q: query,
          kind: activeKind === "all" ? undefined : activeKind,
          page,
          filters: showCategoryFilters ? filterState : undefined,
          lat: userLat,
          lng: userLng,
          includeKindTotals: page === 1,
        })
      : null,
  ]);
  const visibleCategories = categoriesResult.ok
    ? categoriesResult.categories.filter((category) =>
        isPilotSearchCategoryVisible(category.path, availability),
      )
    : [];
  const searchCategoryOptions =
    visibleCategories.length > 0 ? buildSearchCategoryOptions(visibleCategories) : [];
  const categoryLabelMap = buildCategoryLabelMap(searchCategoryOptions);

  const rawTabCounts =
    searchResponse?.kind_totals != null ? kindTotalsToTabCounts(searchResponse.kind_totals) : null;
  const tabCounts = rawTabCounts ? withoutHiddenKinds(rawTabCounts, hiddenKinds) : null;
  const visibleResponse = searchResponse
    ? withVisibleResults(
        searchResponse,
        availability,
        tabCounts,
        activeKind === "all" && encodeSearchFilters(filterState).toString().length === 0,
      )
    : null;

  const view = resolveSearchPageView({
    normalized,
    kind: activeKind,
    searchResponse: visibleResponse,
    tabCounts,
  });

  const categorySuggestions = categoriesResult.ok
    ? buildTopCategorySuggestions(visibleCategories, locale)
    : [];

  // Only suggest what a buyer can open: the categories below already hide empty ones. Fixed search
  // words (phones, chitenge, kitchenware) found nothing on a small catalogue, so none are offered.
  const suggestionTerms: string[] = [];

  const browseDiscoveryChips = [
    {
      key: "categories",
      href: `/${locale}/categories`,
      label: tNav("shop.allCategories"),
    },
    {
      key: "directory",
      href: `/${locale}/vendors`,
      label: tNav("shop.directory"),
    },
    ...(availability.services
      ? [
          {
            key: "services",
            href: `/${locale}/services`,
            label: tNav("shop.services"),
          },
        ]
      : []),
    ...(availability.events
      ? [
          {
            key: "events",
            href: `/${locale}/events`,
            label: tNav("shop.events"),
          },
        ]
      : []),
  ];
  const browseDiscoveryAria = tNav("shop.browseChipsAria");

  const retryParams = new URLSearchParams();
  if (query.length > 0) {
    retryParams.set("q", query);
  }
  if (activeKind !== "all") {
    retryParams.set("kind", activeKind);
  }
  if (page > 1) {
    retryParams.set("page", String(page));
  }
  for (const [key, value] of encodeSearchFilters(filterState).entries()) {
    retryParams.set(key, value);
  }
  // A tab or filter that narrows a query to nothing offers a one-tap way back to
  // the unfiltered query; a plain zero-result search has nothing to reset.
  const zeroResetHref =
    query && (activeKind !== "all" || encodeSearchFilters(filterState).toString().length > 0)
      ? `/${locale}/search?q=${encodeURIComponent(query)}`
      : undefined;
  const retryHref =
    retryParams.toString().length > 0
      ? `/${locale}/search?${retryParams.toString()}`
      : `/${locale}/search`;

  const filterPanelLabels = {
    heading: t("filters.heading"),
    price: t("filters.price"),
    minPrice: t("filters.minPrice"),
    maxPrice: t("filters.maxPrice"),
    priceRangeInvalid: t("filters.priceRangeInvalid"),
    category: t("filters.category"),
    categoryAll: t("filters.categoryAll"),
    apply: t("filters.apply"),
    clear: t("filters.clear"),
    openFilters: t("filters.openFilters"),
    filtersActive: t("filters.filtersActive"),
    facetCount: t.raw("filters.facetCount"),
  };

  const appliedFilterLabels = {
    ariaLabel: t("filters.appliedAria"),
    clearAll: t("filters.clearAll"),
    removeChip: t.raw("filters.removeChip"),
    priceRange: t.raw("filters.priceRange"),
    minPriceOnly: t.raw("filters.minPriceOnly"),
    maxPriceOnly: t.raw("filters.maxPriceOnly"),
  };

  const searchPathname = `/${locale}/search`;

  const categoryCounts =
    view.status === "results" && view.response.facets
      ? Object.fromEntries(
          view.response.facets.categories.map((bucket) => [bucket.value, bucket.count]),
        )
      : {};

  const resultsTabsLabels = {
    ariaLabel: t("tabs.ariaLabel"),
    all: t("tabs.all"),
    products: t("tabs.products"),
    services: t("tabs.services"),
    events: t("tabs.events"),
    vendors: t("tabs.vendors"),
    count: t.raw("tabs.count"),
    resultsCount: t("results.count", {
      count: view.status === "results" ? view.response.total : 0,
    }),
    degraded: t("results.degraded"),
    priceFrom: t.raw("result.priceFrom"),
    category: t.raw("result.category"),
    distanceAway: t.raw("nearMe.distanceAway"),
    openNow: t("nearMe.openNow"),
    closedNow: t("nearMe.closedNow"),
    categoryNames: categoryLabelMap,
    marketplaceListing: t("result.marketplaceListing"),
    wishlist: tCatalog("plp.card.wishlist"),
    wishlistRemove: tCatalog("plp.card.wishlistRemove"),
    mediaEmpty: tCatalog("plp.card.mediaEmpty"),
    noReviews: tCatalog("plp.card.noReviews"),
    reviewCount: (tCatalog as unknown as (key: string, values?: Record<string, number>) => string)(
      "plp.card.reviewCount",
      { count: 0 },
    ),
    offerBadge: buildOfferBadgeLabels((key) => tCatalog.raw(key)),
    productGridAria: t("results.productGridAria"),
    loadMore: t("pagination.loadMore"),
    loading: t("pagination.loading"),
    moreLoaded: t.raw("pagination.moreLoaded"),
    endOfResults: t("pagination.endOfResults"),
    loadError: t("pagination.loadError"),
    retry: t("pagination.retry"),
  };

  const nearMeLabels = {
    enable: t("nearMe.enable"),
    active: t("nearMe.active"),
    locating: t("nearMe.locating"),
    denied: t("nearMe.denied"),
    unsupported: t("nearMe.unsupported"),
    lusakaFallback: t("nearMe.lusakaFallback"),
    clear: t("nearMe.clear"),
    hint: t("nearMe.hint"),
  };

  return (
    // Shop layout already provides the page <main> landmark — avoid nesting.
    <CustomerRouteShell width="full" className="max-w-3xl py-3 sm:py-5 lg:max-w-6xl xl:max-w-7xl">
      {view.status === "results" ? (
        <SearchAnalytics
          normalizedTerm={view.query}
          zeroResult={false}
          resultCount={view.response.total}
        />
      ) : null}
      {view.status === "zero" ? (
        <SearchAnalytics normalizedTerm={view.query} zeroResult resultCount={0} />
      ) : null}

      <div className="mb-3 space-y-3 lg:mb-4">
        <PageHeader
          title={t("title")}
          subtitle={
            query && view.status !== "results" ? t("results.forQuery", { query }) : undefined
          }
          actions={
            query && pilotHide.askVergeo ? (
              <SaveSearchButton
                locale={locale}
                query={query}
                labels={{
                  cta: tCatalog("saveSearch.cta"),
                  saved: tCatalog("saveSearch.saved"),
                  failed: tCatalog("saveSearch.failed"),
                }}
              />
            ) : undefined
          }
        />
        <SearchInput
          locale={locale}
          initialQuery={query || (normalized.status === "invalid" ? (q?.trim() ?? "") : "")}
          autoFocus={!query && normalized.status !== "invalid"}
          preferPageLevelRecents={!query}
          labels={{
            placeholder: t("placeholder"),
            submit: t("submit"),
            ariaLabel: t("input.ariaLabel"),
            suggestionsLabel: t("input.suggestionsLabel"),
            noSuggestions: t("input.noSuggestions"),
            recentTitle: t("recent.title"),
          }}
        />
        {!query ? (
          <BrowseDiscoveryChips ariaLabel={browseDiscoveryAria} chips={browseDiscoveryChips} />
        ) : null}
        {query ? (
          <div className="flex flex-wrap items-center gap-2">
            <NearMeToggle locale={locale} labels={nearMeLabels} />
          </div>
        ) : null}
      </div>

      <RecentSearches
        locale={locale}
        query={query || undefined}
        className="mb-6"
        labels={{
          title: t("recent.title"),
          clear: t("recent.clear"),
          remove: t.raw("recent.remove"),
        }}
      />

      {!query ? (
        <PopularSearches locale={locale} className="mb-6" labels={{ title: t("popular.title") }} />
      ) : null}

      {view.status === "unavailable" ? (
        <SearchUnavailablePanel
          retryHref={retryHref}
          labels={{
            title: t("unavailable.title"),
            body: t("unavailable.body"),
            retry: t("unavailable.retry"),
            browseHeading: t("unavailable.browseHeading"),
          }}
          chips={browseDiscoveryChips}
          browseAriaLabel={browseDiscoveryAria}
        />
      ) : null}

      {view.status === "invalid" ? (
        <EmptyState
          title={t("invalid.title")}
          body={t("invalid.body")}
          data-testid="search-invalid-query"
        />
      ) : null}

      {view.status === "zero" ? (
        <ZeroResults
          query={view.query}
          locale={locale}
          showAskVergeo={pilotHide.askVergeo}
          labels={{
            title: t("noResults.title", { query: view.query }),
            body: t("noResults.body"),
            resetLabel: t("noResults.reset"),
            resetHref: zeroResetHref,
            suggestionsTitle: t("noResults.suggestionsTitle"),
            categoriesTitle: t("noResults.categoriesTitle"),
            suggestionTerms,
            categories: categorySuggestions,
            askVergeoTitle: t("askVergeo.title"),
            askVergeoTeaser: t("askVergeo.teaser"),
            askVergeoSlotLabel: t("askVergeo.slotLabel"),
          }}
        />
      ) : null}

      {view.status === "results" ? (
        <Suspense fallback={<SearchResultsSkeleton />}>
          {showCategoryFilters ? (
            <div className="grid gap-3 lg:grid-cols-[14rem_minmax(0,1fr)] lg:gap-4 xl:grid-cols-[15rem_minmax(0,1fr)]">
              <div className="hidden lg:block">
                <SearchFilterPanel
                  labels={filterPanelLabels}
                  categories={searchCategoryOptions}
                  initialState={filterState}
                  categoryCounts={categoryCounts}
                  showPriceFilters={showPriceFilters}
                />
              </div>
              <div className="flex min-w-0 flex-col gap-3">
                <SearchMobileFilterDrawer
                  labels={filterPanelLabels}
                  categories={searchCategoryOptions}
                  initialState={filterState}
                  categoryCounts={categoryCounts}
                  showPriceFilters={showPriceFilters}
                />
                <SearchAppliedFilterBar
                  pathname={searchPathname}
                  searchParams={filterParams}
                  filterState={filterState}
                  categoryLabels={categoryLabelMap}
                  labels={appliedFilterLabels}
                />
                <ResultsTabs
                  key={`${locale}|${view.query}|${view.kind}|${page}|${JSON.stringify(filterState)}`}
                  locale={locale}
                  query={view.query}
                  activeKind={view.kind}
                  page={page}
                  response={view.response}
                  tabCounts={view.tabCounts}
                  hiddenKinds={hiddenKinds}
                  apiBaseUrl={getApiBaseUrl()}
                  filterState={filterState}
                  userLat={userLat}
                  userLng={userLng}
                  labels={resultsTabsLabels}
                />
              </div>
            </div>
          ) : (
            <ResultsTabs
              key={`${locale}|${view.query}|${view.kind}|${page}`}
              locale={locale}
              query={view.query}
              activeKind={view.kind}
              page={page}
              response={view.response}
              tabCounts={view.tabCounts}
              hiddenKinds={hiddenKinds}
              apiBaseUrl={getApiBaseUrl()}
              userLat={userLat}
              userLng={userLng}
              labels={resultsTabsLabels}
            />
          )}
        </Suspense>
      ) : null}

      {view.status === "results" ? <BackToTop label={t("pagination.backToTop")} /> : null}
    </CustomerRouteShell>
  );
}
