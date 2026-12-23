import { browseCardGridClass, browseProductGridClass } from "@vergeo/ui/src/browse-grid";
import { LinkButton } from "@vergeo/ui/src/link-button";
import { CloudinaryImageStatic } from "@vergeo/ui/src/media/cloudinary-image-static";
import { ServiceCard } from "@vergeo/ui/src/service-card";
import { VendorCard } from "@vergeo/ui/src/vendor-card";
import { VendorLogo } from "@vergeo/ui/src/vendor-logo";
import Link from "next/link";

import { absoluteApiUrl } from "../../../../lib/api-base-url";
import { bookAVisitPath } from "../../../../lib/book-a-visit";
import { fetchJson } from "../../../../lib/fetch-json";

import { categoryDisplayName } from "./category-display-name";
import { dealToListing, fetchDeals } from "./deals-data";
import {
  vendorCommercialTier,
  vendorTrustForCard,
  type VendorLadderLabels,
} from "./directory/vendor-ladder-labels";
import { VendorCoverImage } from "./directory/vendor-media";
import { HomeHeroCarousel } from "./home-hero-carousel-lazy";
import { ListingGrid, type CatalogListing } from "./plp/listing-grid";

import type { AdCreative } from "./home-feed/feed-types";
import type { CategoryRow } from "./merch-data";
import type { ListingCardLabels } from "./plp/listing-card";

type CatalogTranslator = {
  (key: string, values?: Record<string, string | number>): string;
};

/**
 * Data-driven homepage rails (UI-P4 / CUST-HOME-01).
 *
 * Catalogue rails stay available under hybrid layout: configured merch campaigns
 * fill only their own slots and must not suppress discovery (see page.tsx +
 * home-layout.ts). Every rail is empty-safe.
 */

const RAIL_DEPARTMENT_COUNT = 3;
const NEW_RAIL_LIMIT = 8;
const DEPARTMENT_RAIL_LIMIT = 4;
const SERVICES_RAIL_LIMIT = 6;
const VENDORS_RAIL_LIMIT = 6;

type CatalogApiItem = {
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
};

type CatalogApiResponse = {
  items: CatalogApiItem[];
};

export type DepartmentRail = {
  category: CategoryRow;
  listings: CatalogListing[];
};

export type ServiceRailItem = {
  id: string;
  slug: string;
  title: string;
  providerName: string;
  fromNgwee: number | null;
  imagePublicId: string | null;
};

export type VendorRailItem = {
  id: string;
  slug: string;
  displayName: string;
  logoUrl: string | null;
  coverUrl?: string | null;
  preferredBadge: boolean;
  kycTier: number | null;
  commercialTier: string | null;
  verified: boolean;
  landmark: string | null;
  categories: string[];
  ratingAvg: number | null;
  ratingCount: number;
  listingCount: number;
};

export type HomeDefaultData = {
  /** Live flash deals (GET /deals), rendered as the "Today's deals" rail. */
  deals: CatalogListing[];
  newest: CatalogListing[];
  departmentRails: DepartmentRail[];
  services: ServiceRailItem[];
  topVendors: VendorRailItem[];
};

function mapListing(item: CatalogApiItem): CatalogListing {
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

/** Empty-safe catalog fetch: any error or non-OK response yields an empty rail. */
async function fetchRailListings(query: string): Promise<CatalogListing[]> {
  try {
    const url = absoluteApiUrl(`/catalog/listings?${query}`);
    if (!url) {
      return [];
    }
    const data = await fetchJson<CatalogApiResponse>(url, {
      next: { revalidate: 60 },
    });
    return (data.items ?? []).map(mapListing);
  } catch {
    return [];
  }
}

type ServiceApiItem = {
  id: string;
  slug: string;
  title: string;
  from_price_ngwee: number | null;
  portfolio_images: string[];
  provider: { display_name: string };
};

/** Empty-safe services fetch for the home services rail. */
async function fetchServicesRail(limit: number): Promise<ServiceRailItem[]> {
  try {
    const url = absoluteApiUrl("/services");
    if (!url) {
      return [];
    }
    const data = await fetchJson<{ items?: ServiceApiItem[] }>(url, {
      next: { revalidate: 60 },
    });
    return (data.items ?? []).slice(0, limit).map((item) => ({
      id: item.id,
      slug: item.slug,
      title: item.title,
      providerName: item.provider.display_name,
      fromNgwee: item.from_price_ngwee,
      imagePublicId: item.portfolio_images?.[0] ?? null,
    }));
  } catch {
    return [];
  }
}

type VendorApiItem = {
  id: string;
  slug: string;
  display_name: string;
  logo_url: string | null;
  cover_url?: string | null;
  preferred_badge: boolean;
  kyc_tier: number | null;
  commercial_tier: string | null;
  verified: boolean;
  landmark: string | null;
  categories: string[];
  rating_avg: number | null;
  rating_count: number;
  listing_count: number;
};

/** Empty-safe directory fetch, ranked by rating, for the top-vendors rail. */
async function fetchTopVendorsRail(limit: number): Promise<VendorRailItem[]> {
  try {
    const url = absoluteApiUrl("/directory");
    if (!url) {
      return [];
    }
    const data = await fetchJson<{ items?: VendorApiItem[] }>(url, {
      next: { revalidate: 60 },
    });
    return (data.items ?? [])
      .slice()
      .sort(
        (left, right) =>
          (right.rating_avg ?? 0) - (left.rating_avg ?? 0) ||
          right.rating_count - left.rating_count,
      )
      .slice(0, limit)
      .map((item) => ({
        id: item.id,
        slug: item.slug,
        displayName: item.display_name,
        logoUrl: item.logo_url,
        coverUrl: item.cover_url ?? null,
        preferredBadge: item.preferred_badge,
        kycTier: item.kyc_tier,
        commercialTier: item.commercial_tier,
        verified: item.verified,
        landmark: item.landmark,
        categories: item.categories,
        ratingAvg: item.rating_avg,
        ratingCount: item.rating_count,
        listingCount: item.listing_count,
      }));
  } catch {
    return [];
  }
}

export function pickRailDepartments(
  categories: CategoryRow[],
  max: number = RAIL_DEPARTMENT_COUNT,
): CategoryRow[] {
  return categories.slice(0, max);
}

export function hasDefaultHomeContent(categories: CategoryRow[], data: HomeDefaultData): boolean {
  return (
    categories.length > 0 ||
    data.newest.length > 0 ||
    data.departmentRails.some((rail) => rail.listings.length > 0)
  );
}

const DEALS_RAIL_LIMIT = 12;

/** Empty-safe: an unreachable /deals simply hides the rail. */
async function loadDealListings(): Promise<CatalogListing[]> {
  const data = await fetchDeals(DEALS_RAIL_LIMIT);
  return (data?.items ?? []).filter((deal) => deal.listing.in_stock).map(dealToListing);
}

export async function loadHomeDefaultData(categories: CategoryRow[]): Promise<HomeDefaultData> {
  const [core, deals] = await Promise.all([loadCoreHomeData(categories), loadDealListings()]);
  return { ...core, deals };
}

async function loadCoreHomeData(
  categories: CategoryRow[],
): Promise<Omit<HomeDefaultData, "deals">> {
  const departments = pickRailDepartments(categories);
  const departmentPaths = departments.map((category) => category.path).join(",");
  const bffUrl = absoluteApiUrl(
    `/discovery/home?newest_limit=${NEW_RAIL_LIMIT}&department_limit=${DEPARTMENT_RAIL_LIMIT}` +
      `&services_limit=${SERVICES_RAIL_LIMIT}&vendors_limit=${VENDORS_RAIL_LIMIT}` +
      `&trending_limit=0&department_paths=${encodeURIComponent(departmentPaths)}`,
  );

  if (bffUrl) {
    try {
      const data = await fetchJson<{
        newest?: CatalogApiResponse;
        services?: ServiceApiItem[] | { items?: ServiceApiItem[] };
        vendors?: { items?: VendorApiItem[] };
        department_rails?: Array<{
          category_path: string;
          listings?: CatalogApiResponse;
        }>;
      }>(bffUrl, { next: { revalidate: 60 } });

      const serviceItems = Array.isArray(data.services)
        ? data.services
        : (data.services?.items ?? []);

      const departmentRails = departments.map((category) => {
        const rail = data.department_rails?.find((entry) => entry.category_path === category.path);
        return {
          category,
          listings: (rail?.listings?.items ?? []).map(mapListing),
        };
      });

      return {
        newest: (data.newest?.items ?? []).map(mapListing),
        services: serviceItems.slice(0, SERVICES_RAIL_LIMIT).map((item) => ({
          id: item.id,
          slug: item.slug,
          title: item.title,
          providerName: item.provider.display_name,
          fromNgwee: item.from_price_ngwee,
          imagePublicId: item.portfolio_images?.[0] ?? null,
        })),
        topVendors: (data.vendors?.items ?? [])
          .slice()
          .sort(
            (left, right) =>
              (right.rating_avg ?? 0) - (left.rating_avg ?? 0) ||
              right.rating_count - left.rating_count,
          )
          .slice(0, VENDORS_RAIL_LIMIT)
          .map((item) => ({
            id: item.id,
            slug: item.slug,
            displayName: item.display_name,
            logoUrl: item.logo_url,
            coverUrl: item.cover_url ?? null,
            preferredBadge: item.preferred_badge,
            kycTier: item.kyc_tier,
            commercialTier: item.commercial_tier,
            verified: item.verified,
            landmark: item.landmark,
            categories: item.categories,
            ratingAvg: item.rating_avg,
            ratingCount: item.rating_count,
            listingCount: item.listing_count,
          })),
        departmentRails,
      };
    } catch {
      // Fall through to legacy fan-out below.
    }
  }

  const [newest, services, topVendors, departmentListings] = await Promise.all([
    fetchRailListings(`sort=newest&limit=${NEW_RAIL_LIMIT}`),
    fetchServicesRail(SERVICES_RAIL_LIMIT),
    fetchTopVendorsRail(VENDORS_RAIL_LIMIT),
    Promise.all(
      departments.map((category) =>
        fetchRailListings(
          `category_path=${encodeURIComponent(category.path)}&sort=newest&limit=${DEPARTMENT_RAIL_LIMIT}`,
        ),
      ),
    ),
  ]);

  return {
    newest,
    services,
    topVendors,
    departmentRails: departments.map((category, index) => ({
      category,
      listings: departmentListings[index] ?? [],
    })),
  };
}

type HomeHeroBandProps = {
  locale: string;
  t: CatalogTranslator;
  /** Brand wordmark — must remain the strongest first-viewport signal. */
  brandName: string;
  /** Stock signals for curated hero slides (full flat category list). */
  heroCategorySignals?: Pick<CategoryRow, "slug" | "has_listings">[];
  /** Sponsored carousel slides from `GET /home/feed` (first page only). */
  sponsoredSlides?: AdCreative[];
};

/**
 * Merch-first default hero (audit §4.1): rotating carousel with curated imagery,
 * brand + headline + CTAs on slide 1. Escrow ladder lives in HomeTrustStrip.
 */
export function HomeHeroBand({
  locale,
  brandName,
  heroCategorySignals,
  sponsoredSlides,
}: HomeHeroBandProps) {
  return (
    <div data-testid="home-hero-band" className="v-home-hero-band">
      <HomeHeroCarousel
        locale={locale}
        brandName={brandName}
        categories={heroCategorySignals}
        sponsoredSlides={sponsoredSlides}
      />
    </div>
  );
}

type RailLabels = ListingCardLabels;

type HomeProductRailProps = {
  id: string;
  title: string;
  viewAllHref: string;
  viewAllLabel: string;
  listings: CatalogListing[];
  locale: string;
  labels: RailLabels;
  priorityCount?: number;
};

export function HomeProductRail({
  id,
  title,
  viewAllHref,
  viewAllLabel,
  listings,
  locale,
  labels,
  priorityCount = 0,
}: HomeProductRailProps) {
  if (listings.length === 0) {
    return null;
  }

  return (
    <section
      aria-labelledby={id}
      className={[
        "home-rail flex flex-col gap-2",
        id === "home-rail-new" ? "motion-rise" : "motion-fade",
      ].join(" ")}
    >
      <div className="v-fab-clear flex items-baseline justify-between gap-3">
        <h2 id={id} className="font-display text-h3 font-bold text-display-ink">
          {title}
        </h2>
        <Link
          href={viewAllHref}
          className="-my-3 inline-flex min-h-6 shrink-0 items-center py-3 text-sm font-medium text-primary"
        >
          {viewAllLabel}
        </Link>
      </div>
      <ListingGrid
        locale={locale}
        listings={listings}
        labels={labels}
        priorityCount={priorityCount}
        density="compact"
        layout="rail"
      />
    </section>
  );
}

type HomeSellCtaProps = {
  locale: string;
  t: CatalogTranslator;
};

export function HomeSellCta({ locale, t }: HomeSellCtaProps) {
  return (
    <section
      aria-labelledby="home-sell-cta-heading"
      className="flex flex-col gap-4 rounded-lg bg-panel p-6 text-panel-text shadow-2 lg:flex-row lg:items-center lg:justify-between lg:gap-8 lg:p-10"
    >
      <div className="flex flex-col gap-2 lg:max-w-2xl">
        <h2 id="home-sell-cta-heading" className="font-display text-h2 text-panel-text">
          {t("home.sellCta.title")}
        </h2>
        <p className="text-body text-panel-muted">{t("home.sellCta.body")}</p>
      </div>
      <LinkButton
        href={bookAVisitPath(locale)}
        variant="onPanel"
        className="shrink-0 self-start rounded-pill px-6 text-sm font-semibold lg:self-center"
        LinkComponent={Link}
      >
        {t("home.sellCta.cta")}
      </LinkButton>
    </section>
  );
}

type ServicesRailLabels = {
  provider: string;
  fromPrice: string;
  noReviews: string;
  view: string;
};

type HomeServicesRailProps = {
  id: string;
  title: string;
  viewAllHref: string;
  viewAllLabel: string;
  services: ServiceRailItem[];
  locale: string;
  labels: ServicesRailLabels;
};

export function HomeServicesRail({
  id,
  title,
  viewAllHref,
  viewAllLabel,
  services,
  locale,
  labels,
}: HomeServicesRailProps) {
  if (services.length === 0) {
    return null;
  }

  return (
    <section aria-labelledby={id} className="home-rail flex flex-col gap-2">
      <div className="v-fab-clear flex items-baseline justify-between gap-3">
        <h2 id={id} className="font-display text-h3 font-bold text-display-ink">
          {title}
        </h2>
        <Link
          href={viewAllHref}
          className="-my-3 inline-flex min-h-6 shrink-0 items-center py-3 text-sm font-medium text-primary"
        >
          {viewAllLabel}
        </Link>
      </div>
      <div className={browseProductGridClass}>
        {services.map((service) => (
          <Link
            key={service.id}
            href={`/${locale}/s/${service.slug}`}
            className="min-w-0 no-underline"
          >
            <ServiceCard
              title={service.title}
              providerLabel={labels.provider.replace("{provider}", service.providerName)}
              media={
                service.imagePublicId ? (
                  <CloudinaryImageStatic
                    publicId={service.imagePublicId}
                    alt={service.title}
                    width={360}
                    ratio="3/2"
                    sizes="(max-width: 360px) 50vw, (max-width: 720px) 33vw, 25vw"
                    className="h-full w-full object-cover"
                  />
                ) : undefined
              }
              rating={0}
              reviewCount={0}
              noReviewsLabel={labels.noReviews}
              fromNgwee={service.fromNgwee ?? undefined}
              fromPriceLabel={service.fromNgwee !== null ? labels.fromPrice : undefined}
              ctaLabel={labels.view}
            />
          </Link>
        ))}
      </div>
    </section>
  );
}

type VendorsRailLabels = {
  listings: string;
  reviews: string;
  rating: string;
  noReviews: string;
  preferred: string;
  verified: string;
  location: string;
  view: string;
  trustLabels: VendorLadderLabels;
};

type HomeVendorsRailProps = {
  id: string;
  title: string;
  viewAllHref: string;
  viewAllLabel: string;
  vendors: VendorRailItem[];
  locale: string;
  labels: VendorsRailLabels;
};

export function HomeVendorsRail({
  id,
  title,
  viewAllHref,
  viewAllLabel,
  vendors,
  locale,
  labels,
}: HomeVendorsRailProps) {
  if (vendors.length === 0) {
    return null;
  }

  return (
    <section aria-labelledby={id} className="home-rail flex flex-col gap-2">
      <div className="v-fab-clear flex items-baseline justify-between gap-3">
        <h2 id={id} className="font-display text-h3 font-bold text-display-ink">
          {title}
        </h2>
        <Link
          href={viewAllHref}
          className="-my-3 inline-flex min-h-6 shrink-0 items-center py-3 text-sm font-medium text-primary"
        >
          {viewAllLabel}
        </Link>
      </div>
      <div className={browseCardGridClass}>
        {vendors.map((vendor) => {
          const categoryText =
            vendor.categories.length > 0
              ? vendor.categories.map((value) => categoryDisplayName(value)).join(", ")
              : labels.listings;
          const ratingValue =
            vendor.ratingAvg !== null && vendor.ratingCount > 0
              ? labels.rating
                  .replace("{rating}", vendor.ratingAvg.toFixed(1))
                  .replace("{count}", String(vendor.ratingCount))
              : labels.noReviews;
          const trust = vendorTrustForCard(
            { preferredBadge: vendor.preferredBadge, kycTier: vendor.kycTier },
            labels.trustLabels,
          );
          const commercial = vendorCommercialTier(vendor.commercialTier, labels.trustLabels);
          const trustLabel =
            trust.trust === "preferred"
              ? labels.preferred
              : trust.trust === "sector_verified"
                ? labels.trustLabels.trust.sector_verified
                : trust.trust === "id_verified"
                  ? labels.verified
                  : trust.trustLabel;

          return (
            <Link
              key={vendor.id}
              href={`/${locale}/v/${vendor.slug}`}
              className="min-w-0 no-underline"
            >
              <VendorCard
                name={vendor.displayName}
                categoryLabel={categoryText}
                locationLabel={vendor.landmark ?? labels.location}
                cover={
                  vendor.coverUrl ? (
                    <VendorCoverImage
                      coverUrl={vendor.coverUrl}
                      alt=""
                      sizes="(max-width: 640px) 100vw, (max-width: 1024px) 50vw, 25vw"
                    />
                  ) : undefined
                }
                avatar={<VendorLogo src={vendor.logoUrl} name={vendor.displayName} />}
                avatarBare
                trust={trust.trust}
                trustLabel={trustLabel}
                tier={commercial.tier}
                tierLabel={commercial.tierLabel}
                stats={[
                  {
                    label: labels.listings,
                    value: String(vendor.listingCount),
                  },
                  { label: labels.reviews, value: ratingValue },
                ]}
                ctaLabel={labels.view}
              />
            </Link>
          );
        })}
      </div>
    </section>
  );
}
