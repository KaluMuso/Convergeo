import { formatK, loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { brandThemeStyle } from "@vergeo/ui/src/brand-theme";
import { CornerRibbon } from "@vergeo/ui/src/corner-ribbon";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { LinkButton } from "@vergeo/ui/src/link-button";
import { CloudinaryImageStatic } from "@vergeo/ui/src/media/cloudinary-image-static";
import { cldUrl } from "@vergeo/ui/src/media/cloudinary-url";
import {
  buildCanonicalAlternates,
  buildLocaleCanonical,
  buildLocalBusinessJsonLd,
  JsonLdScript,
} from "@vergeo/ui/src/seo/json-ld";
import { buildOgImageUrl } from "@vergeo/ui/src/seo/metadata";
import { Tabs, type TabItem } from "@vergeo/ui/src/tabs";
import { VendorLogo } from "@vergeo/ui/src/vendor-logo";
import Link from "next/link";
import { redirect } from "next/navigation";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { customerSeoDocumentTitle } from "../../../../../lib/page-title";
import { waMeLinkFromRaw } from "../../../../../lib/social/phone";
import { ShareLinkButton } from "../../../_components/share-link-button";
import { ApiUnavailablePanel } from "../../_components/api-unavailable";
import { fetchVendorProfile } from "../../_components/detail-fetch/fetch-vendor";
import { buildStorefrontCompare } from "../../_components/directory/business-home/compare-other-shops";
import {
  ClipsRow,
  directionsHref,
  FindUsSection,
  OffersSection,
  ReviewsSection,
  servicePriceLine,
  StorySection,
  type BusinessBranch,
  type ServiceLabels,
} from "../../_components/directory/business-home/sections";
import {
  visibleSections,
  type BusinessSectionKey,
} from "../../_components/directory/business-home/visible-sections";
import { FollowVendorButton } from "../../_components/directory/follow-vendor-button";
import { OtherBranches, type OtherBranch } from "../../_components/directory/other-branches";
import {
  StorefrontProducts,
  type StorefrontListing,
} from "../../_components/directory/storefront-products";
import {
  buildVendorLadderLabels,
  vendorTrustRibbon,
} from "../../_components/directory/vendor-ladder-labels";
import { VendorCoverImage } from "../../_components/directory/vendor-media";
import { buildOfferBadgeLabels, type OfferBadge } from "../../_components/offers/offer-badge";
import { catalogMadeToOrderLabels } from "../../_components/plp/delivery-labels";
import { catalogLogisticsLabels } from "../../_components/plp/logistics-pills";

import type { DaySchedule } from "../../_components/directory/business-home/open-status";
import type { Metadata } from "next";

export const revalidate = 3600;

type VendorLocation = {
  landmark: string;
  lat: number;
  lng: number;
  hours: Record<string, unknown>;
  /** Normalised open days (API); absent on older API builds. */
  schedule?: DaySchedule[];
};

type VendorProfileApiResponse = {
  vendor: {
    id: string;
    slug: string;
    display_name: string;
    description: string | null;
    logo_url: string | null;
    cover_url: string | null;
    whatsapp_msisdn: string | null;
    preferred_badge: boolean;
    kyc_tier: number | null;
    commercial_tier: string | null;
    verified: boolean;
    order_count: number;
    location: VendorLocation | null;
    locations: VendorLocation[];
    created_at: string | null;
    brand_theme?: { primary: string | null; accent: string | null } | null;
  };
  listings: Array<{
    id: string;
    title: string;
    product_slug: string | null;
    price_ngwee: number;
    condition: string;
    in_stock: boolean;
    image_public_id: string | null;
    product_class: string;
    sale_unit: string;
    unit_step_milli: number;
    min_steps: number;
    fulfilment_mode: string;
    lead_time_days: number | null;
    category_slug?: string | null;
    category_name?: string | null;
    delivery_available?: boolean;
    pickup_available?: boolean;
    other_offers_count?: number;
    other_min_price_ngwee?: number | null;
    rating_avg?: number | null;
    rating_count?: number;
    /** W8 live offer (flag `bundles`), attached server-side by the API. */
    offer_badge?: OfferBadge | null;
  }>;
  services: Array<{
    id: string;
    title: string;
    category: string | null;
    from_price_ngwee: number | null;
    image_public_id: string | null;
    service_area?: string | null;
    bookable?: boolean;
    booking_price_ngwee?: number | null;
  }>;
  events: Array<{
    id: string;
    slug: string;
    title: string;
    image_public_id: string | null;
  }>;
  reviews_summary: {
    rating_avg: number | null;
    rating_count: number;
  };
  /** Multi-branch parent business + its other approved shops (flag-gated). */
  business?: {
    name: string;
    other_branches: OtherBranch[];
  } | null;
  clips?: Array<{
    id: string;
    poster_url: string | null;
    caption: string | null;
  }>;
  offers?: Array<{ id: string; title: string; ends_at: string | null }>;
  offers_enabled?: boolean;
  /** Flag ON and ≥1 live item, per section (API). Absent on older API builds. */
  sections?: Partial<Record<BusinessSectionKey, boolean>>;
};

type PageProps = {
  params: Promise<{ locale: string; slug: string }>;
};

type DirectoryTranslator = {
  (key: string, values?: Record<string, string | number>): string;
  raw: (key: string) => unknown;
};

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

async function getCatalogTranslator(locale: string): Promise<DirectoryTranslator> {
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
  }) as unknown as DirectoryTranslator;
}

const ZAMBIA_LOCALITIES = [
  "lusaka",
  "ndola",
  "kitwe",
  "livingstone",
  "chipata",
  "kabwe",
  "chingola",
  "mufulira",
] as const;

function isCloudinaryPublicId(value: string): boolean {
  return !value.startsWith("http://") && !value.startsWith("https://");
}

/** Absolute image URL for social previews: external URLs pass through, public ids resolve via Cloudinary. */
function vendorOgImageUrl(value: string): string {
  return isCloudinaryPublicId(value) ? cldUrl(value, { width: 1200 }) : value;
}

function inferAddressLocality(landmark: string | null | undefined): string {
  if (!landmark) {
    return "Lusaka";
  }
  const lower = landmark.toLowerCase();
  for (const city of ZAMBIA_LOCALITIES) {
    if (lower.includes(city)) {
      return city.charAt(0).toUpperCase() + city.slice(1);
    }
  }
  return "Lusaka";
}

function buildVendorJsonLd(
  vendor: VendorProfileApiResponse["vendor"],
  reviews: VendorProfileApiResponse["reviews_summary"],
  locale: string,
): Record<string, unknown> {
  const landmark = vendor.location?.landmark ?? null;
  const jsonLd = buildLocalBusinessJsonLd({
    name: vendor.display_name,
    slug: vendor.slug,
    locale,
    description: vendor.description,
    logoUrl: vendor.logo_url,
    landmark,
    lat: vendor.location?.lat ?? null,
    lng: vendor.location?.lng ?? null,
    aggregateRating:
      reviews.rating_count > 0 && reviews.rating_avg !== null
        ? { ratingValue: reviews.rating_avg, reviewCount: reviews.rating_count }
        : null,
  });
  const address = jsonLd.address;
  if (address && typeof address === "object" && landmark) {
    return {
      ...jsonLd,
      address: {
        ...address,
        streetAddress: landmark,
        addressLocality: inferAddressLocality(landmark),
        addressCountry: "ZM",
      },
    };
  }
  return jsonLd;
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale, slug } = await params;
  const profileResult = await fetchVendorProfile(slug);
  if (profileResult.kind === "not_found") {
    const t = await getDirectoryTranslator(locale);
    return {
      title: t("profile.shopNotFoundTitle"),
      robots: { index: false, follow: false },
    };
  }
  if (profileResult.kind !== "vendor") {
    const t = await getDirectoryTranslator(locale);
    return {
      title: t("profile.unavailableTitle"),
      robots: { index: false, follow: false },
    };
  }
  const profile = profileResult.data as VendorProfileApiResponse;

  const t = await getDirectoryTranslator(locale);
  const description = t("profile.metaDescription", {
    name: profile.vendor.display_name,
  });
  const canonicalPath = buildLocaleCanonical(locale, "v", profile.vendor.slug);
  const ogCardUrl = buildOgImageUrl(locale, { type: "shop", slug: profile.vendor.slug });
  const signImage =
    (profile.vendor.logo_url ? vendorOgImageUrl(profile.vendor.logo_url) : "") ||
    (profile.vendor.cover_url ? vendorOgImageUrl(profile.vendor.cover_url) : "");

  const pageTitle = t("profile.shareTitle", { name: profile.vendor.display_name });
  return {
    title: customerSeoDocumentTitle(pageTitle),
    description,
    alternates: buildCanonicalAlternates(locale, "v", profile.vendor.slug),
    openGraph: {
      title: profile.vendor.display_name,
      description: profile.vendor.description ?? description,
      type: "website",
      locale,
      url: canonicalPath,
      // The business's own sign comes first on a shared link (§8.5).
      images: signImage ? [signImage] : [{ url: ogCardUrl }],
    },
    twitter: {
      card: "summary_large_image",
      title: profile.vendor.display_name,
      description,
    },
    robots: { index: true, follow: true },
  };
}

function VendorServicesGrid({
  locale,
  services,
  labels,
}: {
  locale: string;
  services: VendorProfileApiResponse["services"];
  labels: ServiceLabels;
}) {
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-4">
      {services.map((service) => (
        <Link
          key={service.id}
          href={`/${locale}/s/${service.id}`}
          className="card-lift block overflow-hidden rounded-lg border border-border bg-surface no-underline shadow-1"
        >
          <div className="aspect-[4/3] w-full bg-bg-2">
            {service.image_public_id ? (
              <CloudinaryImageStatic
                publicId={service.image_public_id}
                alt={service.title}
                width={360}
                ratio="4/3"
                className="h-full w-full object-cover"
              />
            ) : null}
          </div>
          <div className="space-y-1 p-3">
            <p className="truncate text-sm font-medium text-text">{service.title}</p>
            <p className="text-sm font-semibold text-text" data-testid="service-price">
              {servicePriceLine(service, labels)}
            </p>
            {service.service_area ? (
              <p className="truncate text-xs text-text-2">{labels.area(service.service_area)}</p>
            ) : null}
          </div>
        </Link>
      ))}
    </div>
  );
}

function VendorEventsGrid({
  locale,
  events,
}: {
  locale: string;
  events: VendorProfileApiResponse["events"];
}) {
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-4">
      {events.map((event) => (
        <Link
          key={event.id}
          href={`/${locale}/e/${event.slug}`}
          className="card-lift block overflow-hidden rounded-lg border border-border bg-surface no-underline shadow-1"
        >
          <div className="aspect-[4/3] w-full bg-bg-2">
            {event.image_public_id ? (
              <CloudinaryImageStatic
                publicId={event.image_public_id}
                alt={event.title}
                width={360}
                ratio="4/3"
                className="h-full w-full object-cover"
              />
            ) : null}
          </div>
          <div className="p-3">
            <p className="truncate text-sm font-medium text-text">{event.title}</p>
          </div>
        </Link>
      ))}
    </div>
  );
}

export default async function VendorProfilePage({ params }: PageProps) {
  const { locale, slug } = await params;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const [t, tCatalog, profileResult, baseMessages] = await Promise.all([
    getDirectoryTranslator(locale),
    getCatalogTranslator(locale),
    fetchVendorProfile(slug),
    getMessages(),
  ]);
  const shareLabel = createTranslator({
    locale,
    messages: baseMessages as AbstractIntlMessages,
    namespace: "common",
  })("share.label");

  if (profileResult.kind === "redirect") {
    redirect(`/${locale}/v/${encodeURIComponent(profileResult.slug)}`);
  }
  if (profileResult.kind === "not_found") {
    return (
      <div className="mx-auto w-full max-w-3xl py-10" data-testid="vendor-not-found">
        <EmptyState
          title={t("profile.shopNotFoundTitle")}
          body={t("profile.shopNotFoundBody")}
          action={
            <LinkButton
              href={`/${locale}/vendors`}
              variant="primary"
              className="rounded-lg text-sm"
              LinkComponent={Link}
            >
              {t("profile.shopNotFoundBrowse")}
            </LinkButton>
          }
        />
      </div>
    );
  }
  if (profileResult.kind === "unavailable") {
    return (
      <ApiUnavailablePanel
        retryHref={`/${locale}/v/${encodeURIComponent(slug)}`}
        labels={{
          title: t("profile.unavailableTitle"),
          body: t("profile.unavailableBody"),
          retry: t("profile.unavailableRetry"),
        }}
        testId="vendor-unavailable"
      />
    );
  }
  const profile = profileResult.data as VendorProfileApiResponse;

  const { vendor, listings, services, events, reviews_summary: reviews } = profile;
  const clips = profile.clips ?? [];
  const offers = profile.offers ?? [];
  const show = visibleSections({
    counts: {
      products: listings.length,
      services: services.length,
      events: events.length,
      offers: offers.length,
      clips: clips.length,
    },
    sections: profile.sections,
    offersEnabled: profile.offers_enabled,
  });
  const ladderLabels = buildVendorLadderLabels(t);
  const trustRibbon = vendorTrustRibbon(
    { preferredBadge: vendor.preferred_badge, kycTier: vendor.kyc_tier },
    ladderLabels,
  );
  const compareLabels = {
    count: (count: number) => t("profile.home.compareOthers", { count }),
    from: (priceNgwee: number) => t("profile.home.compareFrom", { price: formatK(priceNgwee) }),
    aria: (title: string) => t("profile.home.compareAria", { title }),
  };
  // Commercial tier (Bronze…Platinum) is a vendor plan — never shown to buyers.
  const listingsForGrid: StorefrontListing[] = listings.map((listing) => ({
    categorySlug: listing.category_slug ?? null,
    categoryName: listing.category_name ?? null,
    id: listing.id,
    title: listing.title,
    productSlug: listing.product_slug,
    vendorName: vendor.display_name,
    priceNgwee: listing.price_ngwee,
    condition: listing.condition,
    inStock: listing.in_stock,
    imagePublicId: listing.image_public_id,
    rating:
      listing.rating_count && listing.rating_count > 0 && listing.rating_avg
        ? listing.rating_avg
        : 0,
    reviewCount: listing.rating_count && listing.rating_count > 0 ? listing.rating_count : 0,
    distanceM: null,
    belowMedian: false,
    deliveryAvailable: listing.delivery_available ?? false,
    pickupAvailable: listing.pickup_available ?? false,
    saleUnit: listing.sale_unit,
    unitStepMilli: listing.unit_step_milli,
    minSteps: listing.min_steps,
    productClass: listing.product_class,
    fulfilmentMode: listing.fulfilment_mode,
    leadTimeDays: listing.lead_time_days,
    compare: buildStorefrontCompare({
      locale,
      productSlug: listing.product_slug,
      title: listing.title,
      otherOffersCount: listing.other_offers_count ?? 0,
      otherMinPriceNgwee: listing.other_min_price_ngwee ?? null,
      labels: compareLabels,
    }),
    offerBadge: listing.offer_badge ?? undefined,
  }));

  const jsonLd = buildVendorJsonLd(vendor, reviews, locale);

  // One home, many kinds of selling (§8.5.6): only the tabs this business uses.
  // Inactive panels stay mounted (hidden) so services and events are in the
  // crawlable HTML, not only the first tab.
  const offeringTabs: TabItem[] = [];
  if (show.products) {
    offeringTabs.push({
      key: "products",
      label: t("profile.tabProducts"),
      panel: (
        <StorefrontProducts
          locale={locale}
          listings={listingsForGrid}
          labels={{
            search: t("profile.searchStore", { name: vendor.display_name }),
            all: t("profile.allCategories"),
            noMatches: t("profile.noMatches"),
          }}
          loadLabels={{
            loadMore: tCatalog("plp.loadMore"),
            loading: tCatalog("plp.loading"),
            moreLoaded: String(tCatalog.raw("plp.moreLoaded")),
            endOfResults: tCatalog("plp.endOfResults"),
            loadError: tCatalog("plp.loadError"),
            retry: tCatalog("plp.retry"),
          }}
          gridLabels={{
            vendor: String(t.raw("listings.vendor")),
            noReviews: t("listings.noReviews"),
            reviewCount: String(t.raw("listings.reviewCount")),
            quickAdd: t("listings.quickAdd"),
            wishlist: t("listings.wishlist"),
            outOfStock: t("listings.outOfStock"),
            conditionNew: t("listings.conditionNew"),
            conditionRefurbished: t("listings.conditionRefurbished"),
            conditionUsed: tCatalog("plp.card.conditionUsed"),
            logistics: catalogLogisticsLabels(tCatalog),
            madeToOrder: catalogMadeToOrderLabels((key) => tCatalog.raw(key)),
            offerBadge: buildOfferBadgeLabels((key) => tCatalog.raw(key)),
          }}
        />
      ),
    });
  }
  if (show.services) {
    offeringTabs.push({
      key: "services",
      label: t("profile.tabServices"),
      panel: (
        <VendorServicesGrid
          locale={locale}
          services={services}
          labels={{
            from: (price) => t("profile.serviceFrom", { price }),
            book: (price) => t("profile.home.serviceBook", { price }),
            quote: t("profile.home.serviceQuote"),
            area: (area) => t("profile.home.serviceArea", { area }),
          }}
        />
      ),
    });
  }
  if (show.events) {
    offeringTabs.push({
      key: "events",
      label: t("profile.tabEvents"),
      panel: <VendorEventsGrid locale={locale} events={events} />,
    });
  }

  const whatsappHref = vendor.whatsapp_msisdn
    ? waMeLinkFromRaw(vendor.whatsapp_msisdn, t("profile.whatsappPrefill"))
    : null;

  const hasRating = reviews.rating_avg !== null && reviews.rating_count > 0;
  const hasAnyStat = hasRating || vendor.order_count > 0;
  const joinedLabel = vendor.created_at
    ? new Intl.DateTimeFormat(locale, {
        month: "short",
        year: "numeric",
      }).format(new Date(vendor.created_at))
    : null;

  const branchSource =
    vendor.locations.length > 0 ? vendor.locations : vendor.location ? [vendor.location] : [];
  const branches: BusinessBranch[] = branchSource.map((branch) => ({
    landmark: branch.landmark,
    lat: branch.lat,
    lng: branch.lng,
    schedule: branch.schedule ?? [],
  }));
  const firstBranch = branches[0] ?? null;
  const dayKey = {
    mon: "dayMon",
    tue: "dayTue",
    wed: "dayWed",
    thu: "dayThu",
    fri: "dayFri",
    sat: "daySat",
    sun: "daySun",
  } as const;

  // Vendor colours re-skin this storefront subtree only (AA-clamped again here).
  const brandStyle = brandThemeStyle(vendor.brand_theme ?? null);
  const brandClass = [
    brandStyle?.["--brand-primary"] ? "v-brand-primary" : "",
    brandStyle?.["--brand-accent"] ? "v-brand-accent" : "",
  ]
    .filter(Boolean)
    .join(" ");

  const secondaryButton =
    "inline-flex min-h-11 items-center justify-center gap-2 rounded border border-border bg-surface px-4 text-sm font-semibold text-text no-underline hover:border-primary focus-visible:outline-none focus-visible:shadow-focusRing";

  return (
    <div
      className={`space-y-5 lg:mx-auto lg:w-full lg:max-w-6xl ${brandClass}`}
      style={brandStyle as React.CSSProperties | undefined}
      data-brand-theme={brandStyle ? "vendor" : undefined}
      data-testid="business-home"
    >
      <JsonLdScript data={jsonLd} />

      {/* The sign (§8.3): the business's own cover, logo and name come first;
          Convergeo is the street, not the shop sign. */}
      <header className="relative">
        <div className="v-cover-fallback relative aspect-[21/9] w-full overflow-hidden rounded-lg sm:max-h-52">
          {vendor.cover_url ? (
            <VendorCoverImage
              coverUrl={vendor.cover_url}
              alt={vendor.display_name}
              priority
              sizes="(max-width: 360px) 100vw, 960px"
            />
          ) : (
            <div aria-hidden className="v-cover-fallback h-full w-full" />
          )}
        </div>
        <div className="flex flex-col items-center gap-2 px-1 pt-2 text-center sm:flex-row sm:flex-wrap sm:items-start sm:gap-4 sm:px-4 sm:pt-3 sm:text-left lg:flex-nowrap">
          {/* relative + z-10: the cover is positioned, so the logo must be too or it paints behind the banner. */}
          <div className="relative z-10 -mt-12 shrink-0 sm:-mt-12" data-testid="vendor-logo-wrap">
            <VendorLogo
              src={vendor.logo_url}
              name={vendor.display_name}
              size={80}
              ring="var(--bg)"
              priority
            />
          </div>
          <div className="min-w-0 flex-1 space-y-1 sm:pt-3">
            <div className="flex flex-wrap items-center justify-center gap-2 sm:justify-start">
              <h1 className="m-0 font-display text-h1 font-bold text-display-ink">
                {vendor.display_name}
              </h1>
              <CornerRibbon trust={trustRibbon.trust} trustLabel={trustRibbon.trustLabel} />
            </div>
            <p className="m-0 flex flex-wrap items-center justify-center gap-x-3 gap-y-1 text-sm text-text-2 sm:justify-start">
              {hasRating ? (
                <span className="font-semibold text-text">
                  ★ {reviews.rating_avg?.toFixed(1)}{" "}
                  <span className="font-normal text-text-2">
                    ({reviews.rating_count} {t("profile.statReviews").toLowerCase()})
                  </span>
                </span>
              ) : null}
              {vendor.order_count > 0 ? (
                <span>
                  {vendor.order_count} {t("profile.statOrders").toLowerCase()}
                </span>
              ) : null}
              {show.products ? (
                <span>{t("profile.statListingsCount", { count: listings.length })}</span>
              ) : null}
              {firstBranch ? <span>{firstBranch.landmark}</span> : null}
              {!hasAnyStat ? (
                <span
                  className="rounded-pill bg-accent-tint px-2.5 py-0.5 text-sm font-semibold text-accent-deep"
                  data-testid="vendor-new-seller"
                >
                  {joinedLabel
                    ? t("profile.newSellerJoined", { date: joinedLabel })
                    : t("profile.newSeller")}
                </span>
              ) : null}
            </p>
          </div>
          {/* Three buttons (§8.3): Follow, WhatsApp, Directions — plus Share. */}
          <div
            className="grid w-full max-w-sm shrink-0 grid-cols-2 gap-2 sm:flex sm:mt-1 sm:w-full sm:max-w-none sm:flex-wrap lg:mt-3 lg:w-auto [&>*]:w-full sm:[&>*]:w-auto [&>*:last-child:nth-child(odd)]:col-span-2 sm:[&>*:last-child:nth-child(odd)]:col-span-1"
            data-testid="vendor-actions"
          >
            <FollowVendorButton
              vendorId={vendor.id}
              locale={locale}
              labels={{
                follow: t("profile.follow"),
                following: t("profile.following"),
              }}
            />
            {whatsappHref ? (
              <a
                className="inline-flex min-h-11 items-center justify-center gap-2 rounded bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)] no-underline hover:bg-[var(--primary-btn-hover)] focus-visible:outline-none focus-visible:shadow-focusRing"
                href={whatsappHref}
                rel="noopener noreferrer"
                target="_blank"
              >
                <svg
                  aria-hidden
                  viewBox="0 0 24 24"
                  className="h-4 w-4"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                >
                  <path d="M4 20l1.3-3.9A8 8 0 1 1 8 18.7L4 20Z" />
                </svg>
                {t("profile.whatsappCta")}
              </a>
            ) : null}
            {firstBranch ? (
              <a
                className={secondaryButton}
                href={directionsHref(firstBranch)}
                rel="noopener noreferrer"
                target="_blank"
                aria-label={t("profile.home.directionsTo", {
                  place: firstBranch.landmark,
                })}
                data-testid="bh-directions"
              >
                {t("profile.home.directions")}
              </a>
            ) : null}
            <ShareLinkButton label={shareLabel} title={vendor.display_name} />
          </div>
        </div>
      </header>

      {profile.business && profile.business.other_branches.length > 0 ? (
        <OtherBranches
          locale={locale}
          branches={profile.business.other_branches}
          labels={{
            heading: t("profile.otherBranches"),
            aria: t("profile.otherBranchesAria", { name: profile.business.name }),
            partOf: t("profile.partOfBusiness", { name: profile.business.name }),
            openNow: t("profile.branchOpenNow"),
            closedNow: t("profile.branchClosedNow"),
            hours: t("profile.branchHours"),
            dayClosed: t("profile.branchDayClosed"),
            hoursLine: (day, hours) => t("profile.hoursLine", { day, hours }),
            phone: t("profile.branchPhone"),
            map: t("profile.branchMap"),
            visit: (name) => t("profile.branchVisit", { name }),
            kmAway: String(t.raw("profile.branchKmAway")),
            metresAway: String(t.raw("profile.branchMetresAway")),
          }}
        />
      ) : null}

      <StorySection heading={t("profile.home.storyHeading")} story={vendor.description} />

      <ClipsRow
        locale={locale}
        clips={show.clips ? clips : []}
        labels={{
          heading: t("profile.home.clipsHeading"),
          watch: t("profile.home.clipWatch"),
        }}
      />

      <OffersSection
        enabled={show.offers}
        offers={offers.map((offer) => ({
          id: offer.id,
          title: offer.title,
          endsLabel: offer.ends_at
            ? t("profile.home.offersEnds", {
                date: new Intl.DateTimeFormat(locale, {
                  day: "numeric",
                  month: "short",
                }).format(new Date(offer.ends_at)),
              })
            : null,
        }))}
        labels={{ heading: t("profile.home.offersHeading") }}
      />

      {offeringTabs.length > 0 ? (
        <Tabs items={offeringTabs} ariaLabel={t("profile.offeringsAria")} mountInactivePanels />
      ) : null}

      <ReviewsSection
        ratingAvg={reviews.rating_avg}
        ratingCount={reviews.rating_count}
        labels={{
          heading: t("profile.tabReviews"),
          summary: t("profile.reviewsSummary", {
            rating: reviews.rating_avg ?? 0,
            count: reviews.rating_count,
          }),
          none: t("profile.noReviews"),
          verifiedOnly: t("profile.home.verifiedOnly"),
        }}
      />

      <FindUsSection
        branches={branches}
        labels={{
          heading: t("profile.home.findUsHeading"),
          directions: t("profile.home.directions"),
          directionsTo: (place) => t("profile.home.directionsTo", { place }),
          hoursNotShared: t("profile.home.hoursNotShared"),
          hoursRange: (opens, closes) => t("profile.home.hoursRange", { opens, closes }),
          day: (day) => t(`profile.home.${dayKey[day]}`),
          open: t("profile.home.openNow"),
          closed: t("profile.home.closedNow"),
          holidayNote: t("profile.home.holidayNote"),
        }}
      />

      {/* Never trap the customer on one shop: the street is one tap away. */}
      <p className="m-0">
        <Link
          href={`/${locale}/vendors`}
          className="inline-flex min-h-11 items-center text-sm font-semibold text-primary"
          data-testid="bh-other-shops"
        >
          {t("profile.home.browseOtherShops")}
        </Link>
      </p>
    </div>
  );
}
