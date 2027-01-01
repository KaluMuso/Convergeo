import { isElectronicsCategoryPath } from "@vergeo/config";
import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { Breadcrumbs } from "@vergeo/ui/src/breadcrumbs";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { LinkButton } from "@vergeo/ui/src/link-button";
import {
  buildBreadcrumbListJsonLd,
  buildCanonicalAlternates,
  buildLocaleCanonical,
  JsonLdScript,
} from "@vergeo/ui/src/seo/json-ld";
import { buildSocialMetadata } from "@vergeo/ui/src/seo/metadata";
import Link from "next/link";
import { notFound, permanentRedirect } from "next/navigation";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";

import { getApiBaseUrl, resolveApiBaseUrl } from "../../../../../lib/api-base-url";
import { fetchJson } from "../../../../../lib/fetch-json";
import { categoryPlpRobots } from "../../../../../lib/seo/category-listing-eligibility";
import { CategoryBanner } from "../../_components/category-banner";
import {
  fetchCategoryPresentations,
  resolveCategoryBanner,
} from "../../_components/category-presentation";
import {
  buildCategoryBreadcrumbCrumbs,
  buildCategoryTree,
  categoryDisplayName,
} from "../../_components/category-tree";
import { LazyBackToTop } from "../../_components/lazy-back-to-top";
import { fetchCategoriesResult } from "../../_components/merch-data";
import { attachOfferBadges } from "../../_components/offers/attach-offer-badges";
import { AppliedFilterBar } from "../../_components/plp/applied-filter-bar";
import { buildCatalogQuery, buildDisplaySearchParams } from "../../_components/plp/catalog-query";
import { ChildCategoryNav } from "../../_components/plp/child-category-nav";
import { catalogMadeToOrderLabels } from "../../_components/plp/delivery-labels";
import { type FacetCounts } from "../../_components/plp/facet-panel";
import { LazyFacetPanel, LazyMobileFilterDrawer } from "../../_components/plp/lazy-plp-facets";
import { type CatalogListing } from "../../_components/plp/listing-grid";
import { PlpBrowseClient } from "../../_components/plp/load-more";
import { decodePlpFilters, plpEmptyBodyMessageKey } from "../../_components/plp/plp-filters";
import { type CatalogSort, SortBar } from "../../_components/plp/sort-bar";

import { CategoryCatalogUnavailable } from "./_components/category-catalog-unavailable";
import { childCategoryRedirectPath, isUnknownCategoryPath } from "./category-redirect";
import Loading from "./skeleton";

import type { Metadata } from "next";

export const revalidate = 60;

type CatalogApiResponse = {
  items: Array<{
    id: string;
    title: string;
    product_slug: string | null;
    vendor_name: string;
    vendor_slug?: string | null;
    price_ngwee: number;
    compare_at_ngwee?: number | null;
    condition: string;
    in_stock: boolean;
    image_public_id: string | null;
    rating: number;
    review_count: number;
    distance_m: number | null;
    below_median?: boolean;
    delivery_available?: boolean;
    pickup_available?: boolean;
    sale_unit?: string;
    unit_step_milli?: number;
    min_steps?: number;
  }>;
  facets: FacetCounts;
  total: number;
  next_cursor: string | null;
};

type PageProps = {
  params: Promise<{ locale: string; slug: string[] }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

type CatalogTranslator = {
  (key: string, values?: Record<string, string | number>): string;
  /**
   * Literal ICU template, placeholders intact. Labels that cross into client
   * components are interpolated there, and `t()` cannot format a message whose
   * values are not known yet — it falls back to the bare key path instead.
   */
  raw: (key: string) => string;
};

async function getCatalogTranslator(locale: string): Promise<CatalogTranslator> {
  const baseMessages = await getMessages();
  const catalogMessages = await loadNamespace(locale as Locale, "catalog");
  const messages = {
    ...baseMessages,
    catalog: catalogMessages,
  } as AbstractIntlMessages;

  return createTranslator({
    locale,
    messages,
    namespace: "catalog",
  }) as unknown as CatalogTranslator;
}

async function getNavTranslator(locale: string): Promise<CatalogTranslator> {
  const baseMessages = await getMessages();
  const navMessages = await loadNamespace(locale as Locale, "nav");
  const messages = {
    ...baseMessages,
    nav: navMessages,
  } as AbstractIntlMessages;

  return createTranslator({
    locale,
    messages,
    namespace: "nav",
  }) as unknown as CatalogTranslator;
}

async function getSearchTranslator(locale: string): Promise<CatalogTranslator> {
  const baseMessages = await getMessages();
  const searchMessages = await loadNamespace(locale as Locale, "search");
  const messages = {
    ...baseMessages,
    search: searchMessages,
  } as AbstractIntlMessages;

  return createTranslator({
    locale,
    messages,
    namespace: "search",
  }) as unknown as CatalogTranslator;
}

function slugToCategoryPath(slug: string[]): string | undefined {
  if (slug.length === 0) {
    return undefined;
  }
  if (slug.length === 1 && slug[0] === "all") {
    return undefined;
  }
  return slug.join("/");
}

async function fetchCatalog(queryString: string): Promise<CatalogApiResponse | null> {
  const baseUrl = resolveApiBaseUrl();
  if (!baseUrl) {
    return null;
  }
  const suffix = queryString ? `?${queryString}` : "";
  try {
    return await fetchJson<CatalogApiResponse>(`${baseUrl}/catalog/listings${suffix}`, {
      next: { revalidate: 60, tags: ["catalog-listings"] },
    });
  } catch {
    return null;
  }
}

function mapListing(item: CatalogApiResponse["items"][number]): CatalogListing {
  return {
    id: item.id,
    title: item.title,
    productSlug: item.product_slug,
    vendorName: item.vendor_name,
    vendorSlug: item.vendor_slug ?? null,
    priceNgwee: item.price_ngwee,
    oldNgwee: item.compare_at_ngwee ?? undefined,
    condition: item.condition,
    inStock: item.in_stock,
    imagePublicId: item.image_public_id,
    rating: item.rating,
    reviewCount: item.review_count,
    distanceM: item.distance_m,
    belowMedian: item.below_median ?? false,
    deliveryAvailable: item.delivery_available ?? false,
    pickupAvailable: item.pickup_available ?? false,
    saleUnit: item.sale_unit,
    unitStepMilli: item.unit_step_milli,
    minSteps: item.min_steps,
  };
}

export function generateStaticParams() {
  return LOCALES.flatMap((locale) => [
    { locale, slug: ["all"] },
    { locale, slug: ["electronics"] },
    { locale, slug: ["fashion-beauty"] },
  ]);
}

export async function generateMetadata({ params, searchParams }: PageProps): Promise<Metadata> {
  const { locale, slug } = await params;
  const resolvedSearch = await searchParams;
  const t = await getCatalogTranslator(locale);
  const categoryPath = slugToCategoryPath(slug);
  const metaCategories = await fetchCategoriesResult();
  const categoryName =
    categoryDisplayName(
      metaCategories.ok ? metaCategories.categories : [],
      categoryPath?.split("/").at(-1),
    ) || t("plp.defaultCategory");

  const canonicalPath = buildLocaleCanonical(locale, "c", ...slug);
  const hasFilters = Object.keys(resolvedSearch).some((key) => !["lat", "lng"].includes(key));
  const catalogQuery = buildCatalogQuery(categoryPath, resolvedSearch);
  const catalogForMeta = await fetchCatalog(catalogQuery);
  const listingTotal = catalogForMeta?.total ?? 0;
  const title = t("plp.title", { category: categoryName });
  const description = t("plp.meta.description", { category: categoryName });

  return {
    title,
    description,
    alternates: buildCanonicalAlternates(locale, "c", ...slug),
    ...buildSocialMetadata({
      title,
      description,
      locale,
      url: canonicalPath,
    }),
    robots: categoryPlpRobots(hasFilters, listingTotal),
  };
}

export default async function CategoryPlpPage({ params, searchParams }: PageProps) {
  const { locale, slug } = await params;
  const resolvedSearch = await searchParams;
  setRequestLocale(locale);

  const presentationRequest = fetchCategoryPresentations();
  const categoriesResult = await fetchCategoriesResult();
  const childRedirect = childCategoryRedirectPath(
    locale,
    slug,
    categoriesResult.ok ? categoriesResult.categories : [],
    resolvedSearch,
  );
  if (childRedirect) {
    permanentRedirect(childRedirect);
  }
  if (categoriesResult.ok && isUnknownCategoryPath(slug, categoriesResult.categories)) {
    notFound();
  }
  return (
    <Suspense fallback={<Loading />}>
      <CategoryContent
        {...{ locale, slug, resolvedSearch, categoriesResult, presentationRequest }}
      />
    </Suspense>
  );
}

async function CategoryContent({
  locale,
  slug,
  resolvedSearch,
  categoriesResult,
  presentationRequest,
}: Awaited<PageProps["params"]> & {
  resolvedSearch: Awaited<PageProps["searchParams"]>;
  presentationRequest: ReturnType<typeof fetchCategoryPresentations>;
  categoriesResult: Awaited<ReturnType<typeof fetchCategoriesResult>>;
}) {
  const [t, tNav, tSearch, presentations] = await Promise.all([
    getCatalogTranslator(locale),
    getNavTranslator(locale),
    getSearchTranslator(locale),
    presentationRequest,
  ]);
  const categoryPath = slugToCategoryPath(slug);
  const categoryName =
    categoryDisplayName(
      categoriesResult.ok ? categoriesResult.categories : [],
      categoryPath?.split("/").at(-1),
    ) || t("plp.defaultCategory");
  const queryString = buildCatalogQuery(categoryPath, resolvedSearch);
  const catalog = await fetchCatalog(queryString);
  const catalogUnavailable = catalog === null;

  const displaySearchParams = buildDisplaySearchParams(resolvedSearch);
  const filterState = decodePlpFilters(displaySearchParams);
  const sort = (resolvedSearch.sort as CatalogSort | undefined) ?? "relevance";
  const hasLocation = Boolean(filterState.lat && filterState.lng);
  const plpEmptyBodyKey = plpEmptyBodyMessageKey(filterState);
  // Nothing in this category and no filter to blame: sorting and filtering zero items is noise.
  const categoryEmpty =
    catalog !== null && catalog.items.length === 0 && plpEmptyBodyKey === "plp.emptyBodyNoFilters";

  // W8: offer pills ("Buy 2 get 1 free") — one cached read; no-op when `bundles` is off.
  const listings = await attachOfferBadges((catalog?.items ?? []).map(mapListing));
  const facets: FacetCounts = catalog?.facets ?? {
    condition: [],
    availability: [],
    rating: [],
    installation_available: [],
    brand: [],
  };
  const showElectronicsFacets = isElectronicsCategoryPath(categoryPath ?? undefined);
  const total = catalog?.total ?? 0;
  const apiBaseUrl = getApiBaseUrl();

  const categoryTree =
    categoriesResult.ok && categoriesResult.categories.length > 0
      ? buildCategoryTree(categoriesResult.categories)
      : [];
  const leafSlug = slug[slug.length - 1] ?? "";
  const activeNav =
    leafSlug && leafSlug !== "all"
      ? categoryTree.find((entry) => entry.slug === leafSlug)
      : undefined;
  const childCategories =
    activeNav?.children.map((child) => ({
      slug: child.slug,
      name: child.name,
    })) ??
    (leafSlug === "all" || !leafSlug
      ? categoryTree.map((entry) => ({ slug: entry.slug, name: entry.name }))
      : []);
  const childParentParts = activeNav ? [activeNav.slug] : [];
  // Admin-set banner for the category being browsed (none on the "all" page).
  const categoryBanner =
    leafSlug && leafSlug !== "all"
      ? resolveCategoryBanner(presentations.get(leafSlug), locale)
      : null;

  const facetLabels = {
    heading: t("plp.facets.heading"),
    price: t("plp.facets.price"),
    minPrice: t("plp.facets.minPrice"),
    maxPrice: t("plp.facets.maxPrice"),
    priceRangeInvalid: t("plp.facets.priceRangeInvalid"),
    condition: t("plp.facets.condition"),
    conditionNew: t("plp.facets.conditionNew"),
    conditionRefurbished: t("plp.facets.conditionRefurbished"),
    conditionUsed: t("plp.facets.conditionUsed"),
    availability: t("plp.facets.availability"),
    inStock: t("plp.facets.inStock"),
    outOfStock: t("plp.facets.outOfStock"),
    rating: t("plp.facets.rating"),
    rating4Plus: t("plp.facets.rating4Plus"),
    rating3Plus: t("plp.facets.rating3Plus"),
    location: t("plp.facets.location"),
    radiusKm: t.raw("plp.facets.radiusKm"),
    apply: t("plp.facets.apply"),
    clear: t("plp.facets.clear"),
    installationAvailable: t("plp.facets.installationAvailable"),
    installationYes: t("plp.facets.installationYes"),
    installationNo: t("plp.facets.installationNo"),
    brand: t("plp.facets.brand"),
  };

  const gridLabels = {
    vendor: t.raw("plp.card.vendor"),
    noReviews: t("plp.card.noReviews"),
    reviewCount: t.raw("plp.card.reviewCount"),
    quickAdd: t("plp.card.quickAdd"),
    quickAddError: t("plp.card.quickAddError"),
    wishlist: t("plp.card.wishlist"),
    wishlistRemove: t("plp.card.wishlistRemove"),
    outOfStock: t("plp.card.outOfStock"),
    discount: t.raw("plp.card.discount"),
    sampleListing: t("home.demo.sampleListing"),
    mediaEmpty: t("plp.card.mediaEmpty"),
    conditionNew: t("plp.card.conditionNew"),
    conditionRefurbished: t("plp.card.conditionRefurbished"),
    conditionUsed: t("plp.card.conditionUsed"),
    logistics: {
      nearest: t.raw("plp.card.pill.nearest"),
      belowMedian: t("plp.card.pill.belowMedian"),
      delivery: t("plp.card.pill.delivery"),
      pickup: t("plp.card.pill.pickup"),
    },
    madeToOrder: catalogMadeToOrderLabels((key) => t.raw(key)),
    offerBadge: {
      bxgy: String(t.raw("offers.badge.bxgy")),
      bundlePercent: String(t.raw("offers.badge.bundlePercent")),
      bundleFixed: t("offers.badge.bundleFixed"),
      buyNPayM: String(t.raw("offers.badge.buyNPayM")),
      freeGift: t("offers.badge.freeGift"),
    },
  };

  const categoryRows = categoriesResult.ok ? categoriesResult.categories : [];
  const breadcrumbCrumbs = buildCategoryBreadcrumbCrumbs(categoryRows, slug);
  const breadcrumbJsonLd = buildBreadcrumbListJsonLd(locale, [
    { name: tNav("shop.home"), path: "" },
    ...breadcrumbCrumbs.map((crumb) => ({
      name: crumb.name,
      path: `c/${crumb.slugParts.join("/")}`,
    })),
  ]);

  const plpPathname = `/${locale}/c/${slug.join("/")}`;
  const activeSearchParams = displaySearchParams;
  const plpRetryQuery = displaySearchParams.toString();
  const plpRetryHref = plpRetryQuery.length > 0 ? `${plpPathname}?${plpRetryQuery}` : plpPathname;

  return (
    // Shop layout already provides the page <main> landmark — avoid nesting.
    <div className="mx-auto flex w-full max-w-7xl flex-col gap-3 lg:gap-4">
      <JsonLdScript data={breadcrumbJsonLd} />
      <Breadcrumbs
        ariaLabel={t("plp.breadcrumbAria")}
        ellipsisLabel="…"
        LinkComponent={Link}
        items={[
          { key: "home", label: tNav("shop.home"), href: `/${locale}` },
          ...breadcrumbCrumbs.map((crumb, index) => {
            const isLast = index === breadcrumbCrumbs.length - 1;
            return {
              key: `category-${crumb.slug}`,
              label: crumb.name,
              ...(isLast ? {} : { href: `/${locale}/c/${crumb.slugParts.join("/")}` }),
            };
          }),
        ]}
      />
      {categoryBanner ? <CategoryBanner banner={categoryBanner} /> : null}
      <header className="flex flex-col gap-1">
        <h1 className="font-display text-h1 text-display-ink">
          {t("plp.title", { category: categoryName })}
        </h1>
        <p className="text-sm text-text-2" data-testid="plp-results-count" aria-live="polite">
          {catalogUnavailable ? t("plp.resultsUnknown") : t("plp.results", { count: total })}
        </p>
      </header>

      <ChildCategoryNav
        locale={locale}
        heading={t("plp.childCategories")}
        categories={childCategories}
        parentSlugParts={childParentParts}
      />

      <div className="grid gap-3 lg:grid-cols-[14rem_minmax(0,1fr)] lg:gap-4 xl:grid-cols-[15rem_minmax(0,1fr)]">
        <div className="hidden lg:block">
          <LazyFacetPanel
            labels={facetLabels}
            facets={facets}
            initialState={filterState}
            showElectronicsFacets={showElectronicsFacets}
          />
        </div>

        <section className="flex min-w-0 flex-col gap-4">
          {/* One compact bar: Filters (modal on < lg) + sort chips. */}
          {categoryEmpty ? null : (
            <div className="flex flex-row-reverse items-center gap-2">
              <div className="min-w-0 flex-1">
                <SortBar
                  labels={{
                    label: t("plp.sort.label"),
                    relevance: t("plp.sort.relevance"),
                    cheapest: t("plp.sort.cheapest"),
                    nearest: t("plp.sort.nearest"),
                    newest: t("plp.sort.newest"),
                    best: t("plp.sort.best"),
                    verified: t("plp.sort.verified"),
                    bundles: t("plp.sort.bundles"),
                    cheapestChip: t("plp.sort.cheapestChip"),
                  }}
                  value={sort}
                  hasLocation={hasLocation}
                />
              </div>
              <LazyMobileFilterDrawer
                labels={{
                  ...facetLabels,
                  openFilters: t("plp.facets.openFilters"),
                  filtersActive: t("plp.facets.filtersActive"),
                }}
                facets={facets}
                initialState={filterState}
                showElectronicsFacets={showElectronicsFacets}
              />
            </div>
          )}

          <AppliedFilterBar
            pathname={plpPathname}
            searchParams={activeSearchParams}
            filterState={filterState}
            labels={{
              ariaLabel: t("plp.filters.appliedAria"),
              clearAll: t("plp.filters.clearAll"),
              // Preserve `{token}` placeholders for client-side chip templating.
              removeChip: t("plp.filters.removeChip", { filter: "{filter}" }),
              priceRange: t("plp.filters.priceRange", {
                min: "{min}",
                max: "{max}",
              }),
              minPriceOnly: t("plp.filters.minPriceOnly", { min: "{min}" }),
              maxPriceOnly: t("plp.filters.maxPriceOnly", { max: "{max}" }),
              conditionNew: t("plp.facets.conditionNew"),
              conditionRefurbished: t("plp.facets.conditionRefurbished"),
              conditionUsed: t("plp.facets.conditionUsed"),
              inStock: t("plp.facets.inStock"),
              outOfStock: t("plp.facets.outOfStock"),
              rating4Plus: t("plp.facets.rating4Plus"),
              rating3Plus: t("plp.facets.rating3Plus"),
              nearMe: t("plp.facets.location"),
              radiusKm: t("plp.facets.radiusKm", { km: "{km}" }),
              installationYes: t("plp.filters.installationYes"),
              installationNo: t("plp.filters.installationNo"),
              brand: t("plp.filters.brand", { brand: "{brand}" }),
            }}
          />

          {catalogUnavailable ? (
            <CategoryCatalogUnavailable
              retryHref={plpRetryHref}
              labels={{
                title: tSearch("unavailable.title"),
                body: tSearch("unavailable.body"),
                retry: tSearch("unavailable.retry"),
              }}
            />
          ) : listings.length === 0 ? (
            <EmptyState
              title={t("plp.emptyTitle")}
              body={t(plpEmptyBodyKey)}
              action={
                categoryEmpty && categoryPath !== undefined ? (
                  <LinkButton href={`/${locale}/c/all`} variant="secondary" LinkComponent={Link}>
                    {t("deals.browse")}
                  </LinkButton>
                ) : undefined
              }
              data-testid="plp-empty"
            />
          ) : (
            <PlpBrowseClient
              key={`${locale}|${queryString}`}
              locale={locale}
              initialListings={listings}
              gridLabels={gridLabels}
              apiBaseUrl={apiBaseUrl}
              queryString={queryString}
              nextCursor={catalog?.next_cursor ?? null}
              labels={{
                loadMore: t("plp.loadMore"),
                loading: t("plp.loading"),
                moreLoaded: t.raw("plp.moreLoaded"),
                endOfResults: t("plp.endOfResults"),
                loadError: t("plp.loadError"),
                retry: t("plp.retry"),
              }}
            />
          )}
        </section>
      </div>
      {!catalogUnavailable && listings.length > 0 ? (
        <LazyBackToTop label={t("plp.backToTop")} />
      ) : null}
    </div>
  );
}
