import { formatK, loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { PageHeader } from "@vergeo/ui/src/page-header";
import { buildCanonicalAlternates, buildLocaleCanonical } from "@vergeo/ui/src/seo/json-ld";
import Link from "next/link";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";

import { absoluteApiUrl, getApiBaseUrl } from "../../../../lib/api-base-url";
import { fetchRead } from "../../../../lib/fetch-read";
import { defaultSocialImages } from "../../../../lib/seo/social-image";
import { fetchShopsPilotDisplay } from "../../../../lib/shops-pilot-display";
import { ApiUnavailablePanel } from "../_components/api-unavailable";
import { BackToTop } from "../_components/back-to-top";
import { BROWSE_PAGE_SIZE, BrowsePager, parseBrowsePage } from "../_components/browse-pager";
import { resolveFacetCategoryLabel } from "../_components/category-display-name";
import { mapDirectoryVendor } from "../_components/directory/directory-wire";
import { FilterBar } from "../_components/directory/filter-bar";
import { productCountTemplates } from "../_components/directory/product-count";
import { ShopDirectoryBrowse } from "../_components/directory/shop-directory-browse";
import { ShopsPilotBanner } from "../_components/directory/shops-pilot-banner";
import { ShopsRecruitCard } from "../_components/directory/shops-recruit-card";

import type { Metadata } from "next";

import { CustomerRouteShell } from "@/components/customer-route-shell";

export const revalidate = 60;

const MIN_SHOPS_FOR_FILTERS = 6;

type DirectoryApiResponse = {
  items: Array<{
    id: string;
    slug: string;
    display_name: string;
    description: string | null;
    logo_url: string | null;
    cover_url?: string | null;
    preferred_badge: boolean;
    kyc_tier: number | null;
    commercial_tier: string | null;
    verified: boolean;
    founding_shop?: boolean;
    landmark: string | null;
    categories: string[];
    rating_avg: number | null;
    rating_count: number;
    listing_count: number;
    created_at?: string | null;
  }>;
  facets: {
    categories: Array<{ value: string; count: number }>;
    locations: Array<{ value: string; count: number }>;
    badges: Array<{ value: string; count: number }>;
  };
  total: number;
};

function directoryFilterQuery(filters: Record<string, string>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value) params.set(key, value);
  }
  return params.toString();
}

type PageProps = {
  params: Promise<{ locale: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

type DirectoryTranslator = {
  (key: string, values?: Record<string, string | number>): string;
  raw(key: string): unknown;
};

function readParam(params: Record<string, string | string[] | undefined>, key: string): string {
  const value = params[key];
  if (Array.isArray(value)) {
    return value[0] ?? "";
  }
  return value ?? "";
}

async function getDirectoryTranslator(locale: string): Promise<DirectoryTranslator> {
  const baseMessages = await getMessages();
  const directoryMessages = await loadNamespace(locale as Locale, "directory");
  const messages = {
    ...baseMessages,
    directory: directoryMessages,
  } as AbstractIntlMessages;

  return createTranslator({
    locale,
    messages,
    namespace: "directory",
  }) as unknown as DirectoryTranslator;
}

type DirectoryFetchResult = { kind: "ok"; data: DirectoryApiResponse } | { kind: "unavailable" };

async function fetchDirectory(query: Record<string, string>): Promise<DirectoryFetchResult> {
  const searchParams = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value) {
      searchParams.set(key, value);
    }
  }

  try {
    const url = absoluteApiUrl(`/directory?${searchParams.toString()}`);
    if (!url) {
      return { kind: "unavailable" };
    }
    const response = await fetchRead(url, {
      next: { revalidate, tags: ["directory"] },
    });
    if (!response.ok) {
      return { kind: "unavailable" };
    }
    return { kind: "ok", data: (await response.json()) as DirectoryApiResponse };
  } catch {
    return { kind: "unavailable" };
  }
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const t = await getDirectoryTranslator(locale);
  return {
    title: t("index.title"),
    description: t("index.subtitle"),
    alternates: buildCanonicalAlternates(locale, "vendors"),
    openGraph: {
      title: t("index.title"),
      description: t("index.subtitle"),
      type: "website",
      locale,
      url: buildLocaleCanonical(locale, "vendors"),
      images: defaultSocialImages(locale),
    },
    robots: { index: true, follow: true },
  };
}

export default async function DirectoryPage({ params, searchParams }: PageProps) {
  const { locale } = await params;
  const resolvedSearchParams = await searchParams;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const t = await getDirectoryTranslator(locale);
  const catalogMessages = await loadNamespace(locale as Locale, "catalog");
  const tCatalog = createTranslator({
    locale,
    messages: { catalog: catalogMessages },
    namespace: "catalog",
  }) as DirectoryTranslator;

  const q = readParam(resolvedSearchParams, "q");
  const category = readParam(resolvedSearchParams, "category");
  const location = readParam(resolvedSearchParams, "location");
  const badges = readParam(resolvedSearchParams, "badges");
  const page = parseBrowsePage(resolvedSearchParams.page);

  const [directoryResult, platformTotalResult, pilotDisplay] = await Promise.all([
    fetchDirectory({
      q,
      category,
      location,
      badges,
      page: String(page),
      page_size: String(BROWSE_PAGE_SIZE),
    }),
    fetchDirectory({ page: "1", page_size: "1" }),
    fetchShopsPilotDisplay(),
  ]);

  if (directoryResult.kind === "unavailable") {
    return (
      <CustomerRouteShell className="flex flex-col gap-4">
        <ApiUnavailablePanel
          retryHref={`/${locale}/vendors`}
          labels={{
            title: t("indexUnavailable.title"),
            body: t("indexUnavailable.body"),
            retry: t("indexUnavailable.retry"),
          }}
        />
      </CustomerRouteShell>
    );
  }

  const directory = directoryResult.data;
  const vendors = directory.items;
  const facets = directory.facets ?? {
    categories: [],
    locations: [],
    badges: [],
  };
  const total = directory.total;
  const productCount = productCountTemplates((count) => t("profile.statListingsCount", { count }));
  const platformShopCount =
    platformTotalResult.kind === "ok" ? platformTotalResult.data.total : null;
  const showFilters =
    platformTotalResult.kind === "unavailable"
      ? true
      : (platformShopCount ?? 0) >= MIN_SHOPS_FOR_FILTERS;
  const showRecruitCard =
    platformTotalResult.kind === "ok" &&
    platformShopCount !== null &&
    platformShopCount < MIN_SHOPS_FOR_FILTERS;

  const categoryLabels = {
    electronics: t("filters.categories.electronics"),
    "fashion-beauty": t("filters.categories.fashion-beauty"),
    "home-living": t("filters.categories.home-living"),
    groceries: t("filters.categories.groceries"),
  };

  const formatFacetLabel = (label: string, count: number) =>
    t("filters.facetCount", { label, count });

  const categoryOptions = facets.categories
    .filter((facet) => facet.value.trim() !== "")
    .map((facet) => ({
      value: facet.value,
      label: formatFacetLabel(resolveFacetCategoryLabel(facet.value, categoryLabels), facet.count),
    }));

  const locationOptions = facets.locations
    .filter((facet) => facet.value.trim() !== "")
    .map((facet) => ({
      value: facet.value,
      label: formatFacetLabel(facet.value, facet.count),
    }));

  const codCapLabel =
    pilotDisplay.codCapNgwee !== null
      ? formatK(pilotDisplay.codCapNgwee, { locale: `${locale}-ZM` })
      : null;
  const payoutThresholdLabel =
    pilotDisplay.payoutThresholdNgwee !== null
      ? formatK(pilotDisplay.payoutThresholdNgwee, { locale: `${locale}-ZM` })
      : null;
  const pilotBannerText =
    codCapLabel !== null
      ? t("index.pilotBanner", { codCap: codCapLabel })
      : t("index.pilotBannerNoCap");
  const recruitPayoutText =
    payoutThresholdLabel !== null
      ? t("index.recruit.payout", { threshold: payoutThresholdLabel })
      : t("index.recruit.payoutNoThreshold");

  return (
    <CustomerRouteShell className="flex flex-col gap-4">
      <PageHeader
        title={t("index.title")}
        subtitle={`${t("index.subtitle")} · ${t("index.results", { count: total })}`}
        actions={
          showRecruitCard ? undefined : (
            <Link
              href={`/${locale}/book-a-visit`}
              className="inline-flex min-h-11 items-center text-sm font-semibold text-primary hover:underline"
            >
              {t("index.becomeVendor")}
            </Link>
          )
        }
      />

      {pilotDisplay.showPilotBanner ? <ShopsPilotBanner text={pilotBannerText} /> : null}

      {showRecruitCard ? (
        <ShopsRecruitCard
          locale={locale}
          title={t("index.recruit.title")}
          body={t("index.recruit.body")}
          feeNote={recruitPayoutText}
          cta={t("index.becomeVendor")}
        />
      ) : null}

      {showFilters ? (
        <Suspense fallback={null}>
          <FilterBar
            locale={locale}
            categoryOptions={categoryOptions}
            locationOptions={locationOptions}
            initialQuery={q}
            initialCategory={category}
            initialLocation={location}
            initialBadges={badges ? badges.split(",") : []}
            labels={{
              heading: t("filters.heading"),
              searchPlaceholder: t("index.searchPlaceholder"),
              category: t("filters.category"),
              location: t("filters.location"),
              badges: t("filters.badges"),
              allCategories: t("filters.allCategories"),
              allLocations: t("filters.allLocations"),
              preferred: t("filters.preferred"),
              verified: t("filters.verified"),
              clear: t("filters.clear"),
            }}
          />
        </Suspense>
      ) : null}

      {vendors.length === 0 ? (
        <EmptyState title={t("empty.title")} body={t("empty.body")} data-testid="directory-empty" />
      ) : (
        <>
          <ShopDirectoryBrowse
            locale={locale}
            initialVendors={vendors.map((vendor) => mapDirectoryVendor(vendor, productCount))}
            productCount={productCount}
            apiBaseUrl={getApiBaseUrl()}
            queryString={directoryFilterQuery({ q, category, location, badges })}
            page={page}
            pageSize={BROWSE_PAGE_SIZE}
            total={total}
            gridLabels={{
              viewShop: t("index.viewShop"),
              newShop: t("card.newShop"),
              foundingShop: t("card.foundingShop"),
              nearLandmark: String(t.raw("card.nearLandmark")),
              defaultLocation: t("card.defaultLocation"),
              verified: t("filters.verified"),
              preferred: t("filters.preferred"),
              categoryLabels,
            }}
            controlLabels={{
              loadMore: tCatalog("plp.loadMore"),
              loading: tCatalog("plp.loading"),
              moreLoaded: String(tCatalog.raw("plp.moreLoaded")),
              endOfResults: tCatalog("plp.endOfResults"),
              loadError: tCatalog("plp.loadError"),
              retry: tCatalog("plp.retry"),
            }}
          />
          {/* Real page links stay in the HTML for search engines and keyboards; scrolling
              loads the next page, and no-JS visitors get the visible pager. */}
          <div className={page > 1 ? "" : "sr-only focus-within:not-sr-only"}>
            <BrowsePager
              locale={locale}
              pathname="/vendors"
              searchParams={{ q, category, location, badges }}
              page={page}
              total={total}
              labels={{
                previous: t("pagination.previous"),
                next: t("pagination.next"),
                page: String(t.raw("pagination.page")),
              }}
            />
          </div>
          <noscript>
            <BrowsePager
              locale={locale}
              pathname="/vendors"
              searchParams={{ q, category, location, badges }}
              page={page}
              total={total}
              labels={{
                previous: t("pagination.previous"),
                next: t("pagination.next"),
                page: String(t.raw("pagination.page")),
              }}
            />
          </noscript>
          <BackToTop label={tCatalog("plp.backToTop")} />
        </>
      )}
    </CustomerRouteShell>
  );
}
