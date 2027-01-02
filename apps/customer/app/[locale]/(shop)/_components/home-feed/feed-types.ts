/**
 * Wire types for `GET /home/feed` (services/api/app/services/home_feed/models.py)
 * plus pure mappers shared by the server renderer and the lazy client loader.
 * No server-only imports — this module is bundled into the client chunk.
 */
import { repairServiceVerticalHref } from "../../../../../lib/shop-internal-href";
import { isDemoListingPublicId } from "../demo-listing";

import type { OfferBadge, OfferBadgeLabels } from "../offers/offer-badge";
import type { CatalogListing } from "../plp/listing-grid";

export type FeedListingWire = {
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
  product_class?: string;
  /** W8 live offer (flag `bundles`), attached server-side by the API. */
  offer_badge?: OfferBadge | null;
};

export type FeedServiceWire = {
  id: string;
  slug: string;
  title: string;
  from_price_ngwee: number | null;
  portfolio_images: string[];
  provider: { display_name: string };
};

export type FeedEventWire = {
  id: string;
  slug: string;
  title: string;
  venue: string | null;
  images: string[];
  next_starts_at: string | null;
  min_price_ngwee: number | null;
  is_free: boolean;
  spots_sold: number;
  spots_total: number;
};

export type FeedVendorWire = {
  id: string;
  slug: string;
  display_name: string;
  logo_url: string | null;
  cover_url?: string | null;
  preferred_badge: boolean;
  verified: boolean;
  landmark: string | null;
  rating_avg: number | null;
  rating_count: number;
  listing_count: number;
};

export type AdCreative = {
  placement_id: string;
  advertiser_name: string;
  image_public_id: string;
  headline: string;
  body: string | null;
  cta_label: string | null;
  cta_href: string;
  external: boolean;
  sponsored: boolean;
  /** Customer route of the promoted item (product/service/event/listing); null for house/external ads. */
  target_href?: string | null;
  /** Customer route of the advertising vendor's storefront (`/v/{slug}`). */
  vendor_href?: string | null;
  vendor_name?: string | null;
};

export type FeedSectionType =
  "category" | "collection" | "rule" | "services" | "events" | "vendors" | "for_you" | "ad_slot";

export type FeedSection = {
  id: string;
  key: string;
  section_type: FeedSectionType;
  layout: "rail" | "grid" | "banner" | "ad";
  title: string | null;
  title_key: string | null;
  view_all_href: string | null;
  listings: FeedListingWire[];
  services: FeedServiceWire[];
  events: FeedEventWire[];
  vendors: FeedVendorWire[];
  ad: AdCreative | null;
  explanation: {
    basis: "personal" | "trending" | "popular";
    top_categories: string[];
  } | null;
};

export type HomeFeedPage = {
  sections: FeedSection[];
  carousel: AdCreative[];
  next_cursor: string | null;
};

export const HOME_FEED_PAGE_SIZE = 4;

/** Serializable label bag built on the server from next-intl and passed down. */
export type FeedLabels = {
  viewAll: string;
  sponsored: string;
  sponsoredBy: string;
  adCta: string;
  loadingMore: string;
  end: string;
  retry: string;
  loadError: string;
  forYouPersonal: string;
  forYouTrending: string;
  free: string;
  fromPrice: string;
  provider: string;
  noReviews: string;
  viewService: string;
  viewEvent: string;
  /** Raw ICU-free template with {filled} and {total}. */
  eventCapacity: string;
  visitStore: string;
  vendorListings: string;
  vendorProductOne: string;
  vendorProductOther: string;
  vendorPreferred: string;
  vendorVerified: string;
  /** home.feed.sections.* → resolved text (for title_key lookups client-side). */
  sectionTitles: Record<string, string>;
  card: {
    vendor: string;
    noReviews: string;
    reviewCount: string;
    quickAdd: string;
    quickAddError?: string;
    wishlist: string;
    wishlistRemove?: string;
    outOfStock: string;
    sampleListing?: string;
    mediaEmpty?: string;
    logistics?: {
      nearest: string;
      belowMedian: string;
      delivery: string;
      pickup: string;
    };
    /** catalog.offers.badge.* — W8 offer pill on feed cards. */
    offerBadge?: OfferBadgeLabels;
  };
};

export function mapFeedListing(item: FeedListingWire): CatalogListing {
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
    productClass: item.product_class,
    offerBadge: item.offer_badge ?? undefined,
  };
}

const SECTION_KEY_PREFIX = "home.feed.sections.";

/** Per-locale admin text wins; otherwise the i18n key; otherwise no heading. */
export function resolveSectionTitle(section: FeedSection, labels: FeedLabels): string | null {
  if (section.title) return section.title;
  if (section.title_key?.startsWith(SECTION_KEY_PREFIX)) {
    const short = section.title_key.slice(SECTION_KEY_PREFIX.length);
    return labels.sectionTitles[short] ?? null;
  }
  return null;
}

/** Internal hrefs are locale-prefixed; external CTAs (already allow-listed) pass through. */
export function localizeHref(href: string, locale: string): string {
  if (!href.startsWith("/") || href.startsWith("//")) return href;
  const localePrefix = `/${locale}`;
  const localized =
    href === localePrefix || href.startsWith(`${localePrefix}/`)
      ? href
      : /^\/(en|bem|nya|fr|zh|sw)(\/|$)/.test(href)
        ? href
        : `${localePrefix}${href === "/" ? "" : href}`;
  return repairServiceVerticalHref(localized, locale);
}

/** A "Trending now" rail needs at least this many products to look like a rail. */
export const MIN_TRENDING_LISTINGS = 4;
export const MIN_SHOPS = 3;

// Count distinct products, not offers from different sellers of the same item.
export function enoughProducts(items: readonly (FeedListingWire | CatalogListing)[]): boolean {
  const products = new Set<string>();
  for (const item of items) {
    const { inStock, imagePublicId, productSlug, id } =
      "in_stock" in item ? mapFeedListing(item) : item;
    if (inStock && !isDemoListingPublicId(imagePublicId)) products.add(productSlug || id);
  }
  return products.size >= MIN_TRENDING_LISTINGS;
}

function isTrendingSection(section: FeedSection): boolean {
  return (
    section.section_type !== "for_you" &&
    (section.key === "trending" || section.title_key === `${SECTION_KEY_PREFIX}trending`)
  );
}

/**
 * Hides the "Trending now" rail when it has fewer than four products, or when at least half
 * of its products already show in a "For you" rail, on the same page or an earlier one (so the
 * shopper does not see the same cards twice). Home loads the feed a few sections at a time, so
 * "Trending now" usually arrives on a later page than "For you".
 */
export function hideRedundantTrending(
  sections: FeedSection[],
  /** Product ids already shown in a "For you" rail on an earlier page. */
  earlierForYouIds: readonly string[] = [],
): FeedSection[] {
  const forYouIds = new Set<string>(earlierForYouIds);
  for (const section of sections) {
    if (section.section_type !== "for_you") continue;
    for (const listing of section.listings) forYouIds.add(listing.id);
  }
  return sections.filter((section) => {
    if (!isTrendingSection(section)) return true;
    if (section.listings.length < MIN_TRENDING_LISTINGS) return false;
    const repeated = section.listings.filter((listing) => forYouIds.has(listing.id)).length;
    return repeated * 2 < section.listings.length;
  });
}

/**
 * Removes closed verticals from admin-governed feed sections: whole services/events
 * sections go, and service/event items inside mixed sections are dropped.
 */
export function restrictFeedSections(
  sections: FeedSection[],
  availability: { services: boolean; events: boolean },
  earlierForYouIds: readonly string[] = [],
): FeedSection[] {
  return hideRedundantTrending(sections, earlierForYouIds)
    .filter(
      (section) =>
        !(section.section_type === "services" && !availability.services) &&
        !(section.section_type === "events" && !availability.events),
    )
    .map((section) => ({
      ...section,
      listings: enoughProducts(section.listings) ? section.listings : [],
      vendors:
        new Set(section.vendors.map((shop) => shop.id)).size >= MIN_SHOPS ? section.vendors : [],
      services: availability.services ? section.services : [],
      events: availability.events ? section.events : [],
    }));
}

/** Sections that must render (non-ad sections need content; ad needs a creative). */
export function isRenderableSection(section: FeedSection): boolean {
  if (section.section_type === "ad_slot") return section.ad !== null;
  return (
    section.listings.length > 0 ||
    section.services.length > 0 ||
    section.events.length > 0 ||
    section.vendors.length > 0
  );
}

/**
 * Admin feed vs legacy rails. The API paginates BEFORE the availability filter, so a
 * first page made only of closed-vertical sections can still have later pages with
 * sellable sections: keep the feed (and its loader) while a continuation cursor exists.
 */
export function shouldUseAdminFeed(
  page: HomeFeedPage,
  availability: { services: boolean; events: boolean },
): boolean {
  if (restrictFeedSections(page.sections, availability).some(isRenderableSection)) return true;
  return page.sections.length > 0 && Boolean(page.next_cursor);
}

/** Wire type for `GET /home/stream` (services/api/app/services/home_feed/stream.py). */
export type HomeStreamPage = {
  items: FeedListingWire[];
  next_cursor: string | null;
};

/** Small pages: ~6 cards is ~3 rows at 360px and a modest JSON payload on 3G. */
export const HOME_STREAM_PAGE_SIZE = 6;

/** "You're all caught up" only shows once the shopper has seen at least this many products. */
export const MIN_PRODUCTS_FOR_END = 8;

export type StreamLabels = {
  title: string;
  loadMore: string;
  loading: string;
  /** Raw template with `{count}`; announced via aria-live after each load. */
  moreLoaded: string;
  endOfResults: string;
  loadError: string;
  retry: string;
};

export type HomeStreamUnavailableLabels = {
  unavailableTitle: string;
  unavailableBody: string;
  unavailableRetry: string;
};
