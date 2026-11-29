import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { PageHeader } from "@vergeo/ui/src/page-header";
import { buildCanonicalAlternates, buildLocaleCanonical } from "@vergeo/ui/src/seo/json-ld";
import Link from "next/link";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";

import { absoluteApiUrl } from "../../../../lib/api-base-url";
import { ApiUnavailablePanel } from "../_components/api-unavailable";
import { BackToTop } from "../_components/back-to-top";
import { BROWSE_PAGE_SIZE, BrowsePager, parseBrowsePage } from "../_components/browse-pager";
import { resolveFacetCategoryLabel } from "../_components/category-display-name";
import { FilterBar } from "../_components/directory/filter-bar";
import { VendorCardGrid } from "../_components/directory/vendor-card-grid";
import { buildVendorLadderLabels } from "../_components/directory/vendor-ladder-labels";

import type { Metadata } from "next";

import { CustomerRouteShell } from "@/components/customer-route-shell";
import { buildPilotEmptyActions } from "@/lib/pilot-labels";

import { BrowseEmptyActions } from "../_components/pilot/browse-empty-actions";

export const revalidate = 60;

type DirectoryApiResponse = {
  items: Array<{
    id: string;
    slug: string;
    display_name: string;
    description: string | null;
    logo_url: string | null;
    preferred_badge: boolean;
    kyc_tier: number | null;
    commercial_tier: string | null;
    verified: boolean;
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

type PageProps = {
  params: Promise<{ locale: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

type DirectoryTranslator = {
  (key: string, values?: Record<string, string | number>): string;
  /** Unformatted message, for templates the client fills in itself. */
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
    const response = await fetch(url, {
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

  const directoryResult = await fetchDirectory({
    q,
    category,
    location,
    badges,
    page: String(page),
    page_size: String(BROWSE_PAGE_SIZE),
  });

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

  const categoryLabels = {
    electronics: t("filters.categories.electronics"),
    "fashion-beauty": t("filters.categories.fashion-beauty"),
    "home-living": t("filters.categories.home-living"),
    groceries: t("filters.categories.groceries"),
  };
  const ladderLabels = buildVendorLadderLabels(t);

  const formatFacetLabel = (label: string, count: number) =>
    t("filters.facetCount", { label, count });

  const categoryOptions = facets.categories.map((facet) => ({
    value: facet.value,
    label: formatFacetLabel(resolveFacetCategoryLabel(facet.value, categoryLabels), facet.count),
  }));

  const locationOptions = facets.locations.map((facet) => ({
    value: facet.value,
    label: formatFacetLabel(facet.value, facet.count),
  }));

  return (
    <CustomerRouteShell className="flex flex-col gap-4">
      <PageHeader
        title={t("index.title")}
        subtitle={`${t("index.subtitle")} · ${t("index.results", { count: total })}`}
        actions={
          <Link
            href={`/${locale}/sell`}
            className="inline-flex min-h-11 items-center text-sm font-semibold text-primary hover:underline"
          >
            {t("index.becomeVendor")}
          </Link>
        }
      />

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
            apply: t("filters.apply"),
            clear: t("filters.clear"),
          }}
        />
      </Suspense>

      {vendors.length === 0 ? (
        <EmptyState
          title={t("empty.title")}
          body={t("empty.body")}
          data-testid="directory-empty"
          action={<BrowseEmptyActions locale={locale} labels={buildPilotEmptyActions(tCatalog)} />}
        />
      ) : (
        <>
          <VendorCardGrid
            locale={locale}
            vendors={vendors.map((vendor) => ({
              id: vendor.id,
              slug: vendor.slug,
              displayName: vendor.display_name,
              description: vendor.description,
              logoUrl: vendor.logo_url,
              preferredBadge: vendor.preferred_badge,
              kycTier: vendor.kyc_tier,
              commercialTier: vendor.commercial_tier,
              verified: vendor.verified,
              landmark: vendor.landmark,
              categories: vendor.categories,
              ratingAvg: vendor.rating_avg,
              ratingCount: vendor.rating_count,
              listingCount: vendor.listing_count,
              createdAt: vendor.created_at,
            }))}
            labels={{
              listings: t("card.listings"),
              reviews: t("card.reviews"),
              rating: String(t.raw("card.rating")),
              noReviews: t("card.noReviews"),
              verifiedSince: String(t.raw("card.verifiedSince")),
              preferredBadge: t("card.preferredBadge"),
              verifiedBadge: t("card.verifiedBadge"),
              trustLabels: ladderLabels,
              viewProfile: t("index.viewProfile"),
              categoryLabels,
              defaultLocation: t("card.defaultLocation"),
            }}
          />
          <BrowsePager
            locale={locale}
            pathname="/vendors"
            searchParams={{ q, category, location, badges }}
            page={page}
            total={total}
            labels={{
              previous: t("pagination.previous"),
              next: t("pagination.next"),
              page: t("pagination.page"),
            }}
          />
          <BackToTop label={tCatalog("plp.backToTop")} />
        </>
      )}
    </CustomerRouteShell>
  );
}
