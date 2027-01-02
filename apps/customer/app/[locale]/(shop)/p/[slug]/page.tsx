import { createApiClient } from "@vergeo/config";
import { formatK, loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { LinkButton } from "@vergeo/ui/src/link-button";
import { cldUrl } from "@vergeo/ui/src/media/cloudinary-url";
import {
  buildBreadcrumbListJsonLd,
  buildCanonicalAlternates,
  buildLocaleCanonical,
  buildProductJsonLd,
  canBuildProductJsonLd,
  JsonLdScript,
  resolveCloudinaryImageUrls,
} from "@vergeo/ui/src/seo/json-ld";
import { buildOgImageUrl, buildSocialMetadata } from "@vergeo/ui/src/seo/metadata";
import dynamic from "next/dynamic";
import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";

import {
  buildWhatsappLink,
  getSupportPhoneTelHref,
} from "../../../(marketing)/contact/_components/config";
import { absoluteApiUrl, getApiBaseUrl } from "../../../../../lib/api-base-url";
import { contactVendorCapabilityAvailable } from "../../../../../lib/enquiries-capability";
import { fetchJson } from "../../../../../lib/fetch-json";
import {
  PRODUCT_REVIEWS_LIST_CACHE_TAG,
  PRODUCT_REVIEWS_REVALIDATE_SECONDS,
  productReviewsCacheTag,
} from "../../../../../lib/product-reviews-cache";
import { readPublicFeatureFlag } from "../../../../../lib/shops-pilot-display";
import { fetchStorefrontConfig } from "../../../../../lib/storefront-config";
import { buildCategoryBreadcrumbCrumbs } from "../../_components/category-tree";
import { isDemoListingPublicId } from "../../_components/demo-listing";
import { OtherShopsRail } from "../../_components/elsewhere/other-shops-rail";
import { fetchCategoriesResult } from "../../_components/merch-data";
import { PdpOfferBox } from "../../_components/offers/pdp-offer-box";
import {
  fetchProduct,
  productCacheTag,
  type Listing,
  type ProductDetail,
} from "../../_components/pdp/fetch-product";
import {
  isIllustrationImage,
  withoutIllustrations,
} from "../../_components/pdp/illustration-marker";
import { LazyPdpDetailsTabs } from "../../_components/pdp/lazy-pdp-details-tabs";
import { LazyAboutThisItem, LazyPdpSpecTable } from "../../_components/pdp/lazy-pdp-fold";
import { LazyProductQuestions } from "../../_components/pdp/lazy-product-questions";
import { LazyProductViewTracker } from "../../_components/pdp/lazy-product-view-tracker";
import { NoSellersPanel } from "../../_components/pdp/no-sellers-panel";
import {
  PdpInteractiveBody,
  type ProductListing,
} from "../../_components/pdp/pdp-interactive-body";
import { PdpRatingChip } from "../../_components/pdp/pdp-rating-chip";
import {
  RelatedProducts,
  type RelatedProductsLabels,
} from "../../_components/pdp/related-products";
import { ReviewsSkeleton } from "../../_components/pdp/reviews-skeleton";
import { groupSpecRows } from "../../_components/pdp/spec-groups";
import { specRowsFromJson } from "../../_components/pdp/specs-table";

import {
  productAggregateRatingForJsonLd,
  productReviewAggregateFromList,
  type ProductReviewAggregate,
} from "./_components/product-review-aggregate";

import type { ReviewRow, ReviewsSectionLabels } from "./_components/reviews-section";
import type { FeedListingWire } from "../../_components/home-feed/feed-types";
import type { ComparisonListing } from "../../_components/pdp/comparison";
import type { ListingCondition } from "../../_components/pdp/condition-badge";
import type { Metadata } from "next";

// Must be a literal for Next.js segment config (imported constants are rejected).
export const revalidate = 300;

type CatalogTranslator = {
  (key: string, values?: Record<string, string | number>): string;
  /**
   * Literal ICU template, placeholders intact. Labels that cross into client
   * components are interpolated there, and `t()` cannot format a message whose
   * values are not known yet — it falls back to the bare key path instead.
   */
  raw: (key: string) => string;
};

type ComparisonApiListing = {
  id: string;
  price_ngwee: number;
  condition: ListingCondition;
  vendor: {
    id: string;
    slug: string;
    display_name: string;
    preferred_badge: boolean;
    rating_avg: number | null;
    rating_count: number;
    lat: number | null;
    lng: number | null;
    landmark: string | null;
  };
  delivery_available: boolean;
  pickup_available: boolean;
  delivery_fee_ngwee?: number | null;
  delivery_funding?: "customer" | "vendor" | "platform" | null;
};

type ComparisonApiResponse = {
  product_id: string;
  product_slug: string;
  listing_count: number;
  listings: ComparisonApiListing[];
  cod_cap_ngwee?: number;
  cod_chips_enabled?: boolean;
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

async function fetchComparison(slug: string): Promise<ComparisonApiResponse | null> {
  try {
    const url = absoluteApiUrl(`/products/${encodeURIComponent(slug)}/comparison`);
    if (!url) {
      return null;
    }
    const response = await fetch(url, {
      next: {
        revalidate,
        tags: [productCacheTag(slug), "products", "comparison"],
      },
    });

    if (!response.ok) {
      return null;
    }

    return (await response.json()) as ComparisonApiResponse;
  } catch {
    const client = createApiClient({ baseUrl: getApiBaseUrl() });
    try {
      return await client.request<ComparisonApiResponse>(
        `/products/${encodeURIComponent(slug)}/comparison`,
      );
    } catch {
      return null;
    }
  }
}

type ProductReviewsApiResponse = {
  items: ReviewRow[];
  rating_avg: number | null;
  rating_count: number;
};

async function fetchProductReviews(productId: string): Promise<{
  items: ReviewRow[];
  aggregate: ProductReviewAggregate;
} | null> {
  try {
    const url = absoluteApiUrl(`/reviews?product_id=${encodeURIComponent(productId)}`);
    if (!url) {
      return null;
    }
    const response = await fetch(url, {
      next: {
        revalidate: PRODUCT_REVIEWS_REVALIDATE_SECONDS,
        tags: [PRODUCT_REVIEWS_LIST_CACHE_TAG, productReviewsCacheTag(productId)],
      },
    });

    if (!response.ok) {
      return null;
    }

    const payload = (await response.json()) as ProductReviewsApiResponse | ReviewRow[];
    // Prefer wrapped ProductReviewsResponse (rating_avg / rating_count).
    // Tolerate a legacy bare array during rollout — never invent aggregates.
    if (Array.isArray(payload)) {
      return {
        items: payload,
        aggregate: { rating_avg: null, rating_count: 0 },
      };
    }
    return {
      items: payload.items ?? [],
      aggregate: {
        rating_avg: payload.rating_avg ?? null,
        rating_count: typeof payload.rating_count === "number" ? payload.rating_count : 0,
      },
    };
  } catch {
    return null;
  }
}

/**
 * Reviews are below the fold and the PDP renders dynamically (reads searchParams),
 * so this is isolated in a Suspense boundary — the review fetch streams in instead
 * of blocking the document's TTFB. Fails silent: the section is omitted on error.
 */
async function ReviewsPanel({
  locale,
  productId,
  cloudName,
  labels,
  hideHeading = false,
}: {
  locale: string;
  productId: string;
  cloudName?: string;
  labels: ReviewsSectionLabels;
  hideHeading?: boolean;
}) {
  const payload = await fetchProductReviews(productId);
  if (!payload) {
    return null;
  }
  return (
    <ReviewsSection
      locale={locale}
      reviews={payload.items}
      cloudName={cloudName}
      labels={labels}
      hideHeading={hideHeading}
    />
  );
}

async function PdpReviewRatingHeader({
  locale,
  productId,
  productSlug,
  t,
}: {
  locale: string;
  productId: string;
  productSlug: string;
  t: (key: string, values?: Record<string, string | number>) => string;
}) {
  const payload = await fetchProductReviews(productId);
  if (!payload) {
    return null;
  }
  const reviewAggregate = productAggregateRatingForJsonLd(
    productReviewAggregateFromList(payload.items, payload.aggregate),
  );
  if (!reviewAggregate) {
    return null;
  }
  const photoReviewCount = payload.items.filter((row) => row.photos.length > 0).length;
  return (
    <PdpRatingChip
      locale={locale}
      productSlug={productSlug}
      ratingAvg={reviewAggregate.ratingValue}
      ratingCount={reviewAggregate.reviewCount}
      photoReviewCount={photoReviewCount}
      starsAriaLabel={t("pdp.value.rating.starsAria", {
        rating: reviewAggregate.ratingValue,
      })}
      ratingSummary={t("pdp.value.rating.summary", {
        rating: reviewAggregate.ratingValue,
        count: reviewAggregate.reviewCount,
      })}
      photoReviewsLink={t("pdp.value.rating.photoReviews", {
        count: photoReviewCount,
      })}
    />
  );
}

async function PdpProductJsonLd({
  product,
  locale,
  productId,
}: {
  product: ProductDetail;
  locale: string;
  productId: string;
}) {
  const payload = await fetchProductReviews(productId);
  const reviewAggregate = productAggregateRatingForJsonLd(
    productReviewAggregateFromList(payload?.items ?? [], payload?.aggregate),
  );
  const productJsonLdInput = {
    name: product.name,
    slug: product.slug,
    locale,
    brand: product.brand,
    description: product.description?.trim() || undefined,
    imageUrls: productImageUrls(product),
    offers: product.listings.map((listing) => ({
      priceNgwee: listing.price_ngwee,
      inStock: listing.in_stock,
      sellerName: listing.vendor.display_name,
    })),
    aggregateRating: reviewAggregate,
  };
  const productJsonLd = canBuildProductJsonLd(productJsonLdInput)
    ? buildProductJsonLd(productJsonLdInput)
    : null;
  return productJsonLd ? <JsonLdScript data={productJsonLd} /> : null;
}

/** Below the fold and already streamed: split from the PDP entry chunk. */
const ReviewsSection = dynamic(() =>
  import("./_components/reviews-section").then((mod) => mod.ReviewsSection),
);

function selectListing(listings: Listing[], listingId?: string): Listing | null {
  if (listings.length === 0) {
    return null;
  }
  if (listingId) {
    const selected = listings.find((listing) => listing.id === listingId);
    if (selected) {
      return selected;
    }
  }
  return listings[0] ?? null;
}

function descriptionParagraphs(description: string | null): string[] {
  if (!description) {
    return [];
  }
  return description
    .split(/\n+/)
    .map((paragraph) => paragraph.trim())
    .filter((paragraph) => paragraph.length > 0);
}

function hasUsablePublicId(publicId: string | null | undefined): publicId is string {
  return typeof publicId === "string" && publicId.trim().length > 0;
}

function galleryImages(
  product: ProductDetail,
  selectedListing: Listing | null,
  alt: string,
): Array<{ publicId: string; alt: string }> {
  const listingImages = (selectedListing?.images ?? []).filter((image) =>
    hasUsablePublicId(image.public_id),
  );
  const productImages = product.images.filter((image) => hasUsablePublicId(image.public_id));
  const source = listingImages.length > 0 ? listingImages : productImages;

  return source.map((image) => ({
    publicId: image.public_id.trim(),
    alt,
  }));
}

function formatMemberSince(isoDate: string | null | undefined, locale: string): string | null {
  if (!isoDate) {
    return null;
  }
  const parsed = new Date(`${isoDate}T12:00:00Z`);
  if (Number.isNaN(parsed.getTime())) {
    return null;
  }
  return new Intl.DateTimeFormat(locale, {
    month: "long",
    year: "numeric",
    timeZone: "Africa/Lusaka",
  }).format(parsed);
}

function toProductListings(
  product: ProductDetail,
  alt: string,
  lowStockThreshold: number | null,
  locale: string,
): ProductListing[] {
  return product.listings.map((listing) => ({
    id: listing.id,
    title: listing.title,
    priceNgwee: listing.price_ngwee,
    condition: listing.condition,
    productClass: listing.product_class ?? "A",
    stockMode: listing.stock_mode,
    stockQty: listing.stock_qty,
    lowStockThreshold,
    moq: listing.moq,
    inStock: listing.in_stock,
    saleUnit: listing.sale_unit ?? "each",
    unitStepMilli: listing.unit_step_milli ?? 1_000,
    minSteps: listing.min_steps ?? 1,
    leadTimeDays: listing.lead_time_days ?? null,
    vendorCapacityPerWeek: listing.vendor_capacity_per_week ?? null,
    fulfilmentMode: listing.fulfilment_mode ?? "stocked",
    vendor: {
      slug: listing.vendor.slug,
      displayName: listing.vendor.display_name,
      preferredBadge: listing.vendor.preferred_badge,
      ratingAvg: listing.vendor.rating_avg,
      ratingCount: listing.vendor.rating_count,
      landmark: listing.vendor.location?.landmark ?? null,
      verified: listing.vendor.verified ?? false,
      memberSince: formatMemberSince(listing.vendor.member_since, locale),
      openDays: listing.vendor.open_days ?? null,
    },
    images: listing.images
      .filter((image) => hasUsablePublicId(image.public_id))
      .map((image) => ({
        publicId: image.public_id.trim(),
        alt,
      })),
    optionGroups: (listing.option_groups ?? []).map((group) => ({
      id: group.id,
      name: group.name,
      display: group.display === "swatch" ? ("swatch" as const) : ("pill" as const),
      values: group.values.map((value) => ({
        id: value.id,
        label: value.label,
        swatchHex: value.swatch_hex ?? null,
      })),
    })),
    variants: (listing.variants ?? []).map((variant) => ({
      id: variant.id,
      sku: variant.sku ?? null,
      optionValueIds: variant.option_value_ids,
      priceNgwee: variant.price_ngwee,
      compareAtNgwee: variant.compare_at_ngwee ?? null,
      stockQty: variant.stock_qty ?? null,
      inStock: variant.in_stock,
      imagePublicId: variant.image_public_id ?? null,
    })),
  }));
}

function toComparisonListings(
  comparison: ComparisonApiResponse | null,
  product: ProductDetail,
): ComparisonListing[] {
  if (comparison) {
    return comparison.listings.map((listing) => ({
      id: listing.id,
      priceNgwee: listing.price_ngwee,
      condition: listing.condition,
      vendor: {
        id: listing.vendor.id,
        slug: listing.vendor.slug,
        displayName: listing.vendor.display_name,
        preferredBadge: listing.vendor.preferred_badge,
        ratingAvg: listing.vendor.rating_avg,
        ratingCount: listing.vendor.rating_count,
        lat: listing.vendor.lat,
        lng: listing.vendor.lng,
        landmark: listing.vendor.landmark,
      },
      deliveryAvailable: listing.delivery_available,
      pickupAvailable: listing.pickup_available,
      deliveryFeeNgwee: listing.delivery_fee_ngwee ?? null,
      deliveryFunding: listing.delivery_funding ?? null,
    }));
  }

  return product.listings.map((listing) => ({
    id: listing.id,
    priceNgwee: listing.price_ngwee,
    condition: listing.condition,
    vendor: {
      id: listing.vendor.id,
      slug: listing.vendor.slug,
      displayName: listing.vendor.display_name,
      preferredBadge: listing.vendor.preferred_badge,
      ratingAvg: listing.vendor.rating_avg,
      ratingCount: listing.vendor.rating_count,
      lat: listing.vendor.location?.lat ?? null,
      lng: listing.vendor.location?.lng ?? null,
      landmark: listing.vendor.location?.landmark ?? null,
    },
    deliveryAvailable: listing.vendor.location !== null,
    pickupAvailable: false,
  }));
}

function productImageUrls(product: ProductDetail): string[] {
  // AI illustrations are never product data for Google (they are not the real product).
  return resolveCloudinaryImageUrls(
    withoutIllustrations(product.images.map((image) => image.public_id)),
  );
}

function lowestListingPriceNgwee(listings: Listing[]): number | null {
  if (listings.length === 0) {
    return null;
  }
  return listings.reduce(
    (lowest, listing) => Math.min(lowest, listing.price_ngwee),
    listings[0]?.price_ngwee ?? Number.POSITIVE_INFINITY,
  );
}

type PageProps = {
  params: Promise<{ locale: string; slug: string }>;
  searchParams: Promise<{ listing?: string }>;
};

export function generateStaticParams() {
  return LOCALES.flatMap((locale) => [{ locale, slug: "itel-a70" }]);
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale, slug } = await params;
  const t = await getCatalogTranslator(locale);
  const result = await fetchProduct(slug);

  if (result.kind !== "product") {
    return {
      title:
        result.kind === "unavailable" ? t("pdp.unavailableTitle") : t("pdp.meta.notFoundTitle"),
      robots: { index: false, follow: false },
    };
  }

  const product = result.data;
  const trimmedDescription = product.description?.trim();
  const minPrice = lowestListingPriceNgwee(product.listings);
  const description =
    trimmedDescription && trimmedDescription.length > 0
      ? trimmedDescription
      : minPrice !== null
        ? t("pdp.meta.descriptionWithPrice", {
            name: product.name,
            count: product.listing_count,
            price: formatK(minPrice),
          })
        : t("pdp.meta.descriptionFallback", { name: product.name });
  const canonicalPath = buildLocaleCanonical(locale, "p", product.slug);
  const ogImageUrl = buildOgImageUrl(locale, { type: "product", slug: product.slug });

  const indexable = product.listings.length > 0;

  return {
    title: product.name,
    description,
    alternates: buildCanonicalAlternates(locale, "p", product.slug),
    ...buildSocialMetadata({
      title: product.name,
      description,
      locale,
      url: canonicalPath,
      // Real product photo first (WhatsApp picks the first), then the
      // generated name + price card.
      imageUrls: [
        ...(product.images[0]?.public_id && !isIllustrationImage(product.images[0].public_id)
          ? [cldUrl(product.images[0].public_id, { width: 1200 })]
          : []),
        ogImageUrl,
      ].filter((url) => url.length > 0),
    }),
    robots: {
      index: indexable,
      follow: indexable,
    },
  };
}

// A product without an active offer has no seller to seed the usual shop rails.
async function AvailableAlternatives({
  category,
  slug,
  locale,
  labels,
}: {
  category: string;
  slug: string;
  locale: string;
  labels: RelatedProductsLabels;
}) {
  const query = new URLSearchParams({
    category_path: category,
    availability: "in_stock",
    limit: "12",
  });
  const url = absoluteApiUrl(`/catalog/listings?${query}`);
  if (!url) return null;
  const data = await fetchJson<{ items: FeedListingWire[] }>(url, {
    next: { revalidate: 60 },
  }).catch(() => null);
  if (!Array.isArray(data?.items)) return null;
  const seen = new Set([slug]);
  const items = data.items.flatMap((item) => {
    if (
      !item.in_stock ||
      !item.product_slug ||
      seen.has(item.product_slug) ||
      isDemoListingPublicId(item.image_public_id)
    )
      return [];
    seen.add(item.product_slug);
    return [
      {
        slug: item.product_slug,
        listing_id: item.id,
        vendor_name: item.vendor_name,
        name: item.title,
        image_public_id: item.image_public_id,
        from_price_ngwee: item.price_ngwee,
      },
    ];
  });
  return <RelatedProducts items={items.slice(0, 4)} locale={locale} labels={labels} />;
}

export default async function ProductPage({ params, searchParams }: PageProps) {
  const { locale, slug } = await params;
  const { listing: listingId } = await searchParams;

  if (!LOCALES.includes(locale as Locale)) {
    notFound();
  }

  setRequestLocale(locale);
  const t = await getCatalogTranslator(locale);
  const tNav = await getNavTranslator(locale);
  const [result, contactVendorEnabled, storefrontConfig, categoriesResult, payAtDoor] =
    await Promise.all([
      fetchProduct(slug),
      contactVendorCapabilityAvailable(),
      fetchStorefrontConfig(),
      fetchCategoriesResult(),
      readPublicFeatureFlag("pay_at_door"),
    ]);

  if (result.kind === "redirect") {
    redirect(`/${locale}/p/${result.slug}`);
  }

  if (result.kind === "not_found") {
    notFound();
  }

  if (result.kind === "unavailable") {
    const retryHref = `/${locale}/p/${encodeURIComponent(slug)}`;
    return (
      <div className="mx-auto w-full max-w-3xl py-10">
        <EmptyState
          title={t("pdp.unavailableTitle")}
          body={t("pdp.unavailableBody")}
          data-testid="pdp-unavailable"
          action={
            <LinkButton
              href={retryHref}
              variant="primary"
              className="rounded-lg text-sm"
              LinkComponent={Link}
            >
              {t("pdp.unavailableRetry")}
            </LinkButton>
          }
        />
      </div>
    );
  }

  const product = result.data;
  const comparison = await fetchComparison(slug);
  const selectedListing = selectListing(product.listings, listingId);
  // W8 "Bundle & save": offers of the listing being bought (flag `bundles`).
  const offerListingId = selectedListing?.id ?? product.listings[0]?.id ?? null;
  const singleVendor = product.listing_count === 1;
  const specRows = specRowsFromJson(product.spec);
  const images = galleryImages(product, selectedListing, product.name);
  const productCategory =
    categoriesResult.ok && categoriesResult.categories.length > 0
      ? categoriesResult.categories.find((category) => category.id === product.category_id)
      : undefined;
  const categoryRows = categoriesResult.ok ? categoriesResult.categories : [];
  const categorySlugParts = productCategory?.path.split("/").filter(Boolean) ?? [];
  const categoryCrumbs = buildCategoryBreadcrumbCrumbs(categoryRows, categorySlugParts);
  const breadcrumbItems = [
    { name: tNav("shop.home"), path: "" },
    ...categoryCrumbs.map((crumb) => ({
      name: crumb.name,
      path: `c/${crumb.slugParts.join("/")}`,
    })),
    { name: product.name, path: `p/${product.slug}` },
  ];
  const breadcrumbJsonLd = buildBreadcrumbListJsonLd(locale, breadcrumbItems);
  const productListings = toProductListings(
    product,
    product.name,
    storefrontConfig.lowStockThreshold,
    locale,
  );
  const comparisonListings = toComparisonListings(comparison, product);
  const comparisonCodCapNgwee = comparison?.cod_cap_ngwee ?? 50_000;
  const comparisonCodChipsEnabled = payAtDoor && comparison?.cod_chips_enabled !== false;
  const overviewParagraphs = descriptionParagraphs(product.description);

  const reviewsPanel = (
    <Suspense fallback={<ReviewsSkeleton />}>
      <ReviewsPanel
        locale={locale}
        productId={product.id}
        cloudName={process.env.NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME}
        hideHeading
        labels={{
          heading: t("reviews.heading"),
          empty: t("reviews.empty"),
          writeCta: t("reviews.writeCta"),
          starsAria: t.raw("reviews.starsAria"),
          photoAlt: t("reviews.photoAlt"),
          vendorReply: t("reviews.vendorReply"),
          galleryPrevious: t("reviews.galleryPrevious"),
          galleryNext: t("reviews.galleryNext"),
          galleryIndicator: t.raw("reviews.galleryIndicator"),
          starFilled: t("reviews.starFilled"),
          starEmpty: t("reviews.starEmpty"),
          distributionHeading: t("reviews.distributionHeading"),
          distributionRowAria: t.raw("reviews.distributionRowAria"),
          verifiedPurchase: t("reviews.verifiedPurchase"),
          lightboxTitle: t("reviews.lightboxTitle"),
          report: {
            cta: t("reviews.report.cta"),
            heading: t("reviews.report.heading"),
            reasonLegend: t("reviews.report.reasonLegend"),
            submit: t("reviews.report.submit"),
            cancel: t("reviews.report.cancel"),
            success: t("reviews.report.success"),
            signedOut: t("reviews.report.signedOut"),
            error: t("reviews.report.error"),
            reasons: [
              { value: "spam", label: t("reviews.report.reasons.spam") },
              { value: "abuse", label: t("reviews.report.reasons.abuse") },
              {
                value: "private_info",
                label: t("reviews.report.reasons.privateInfo"),
              },
              {
                value: "not_relevant",
                label: t("reviews.report.reasons.notRelevant"),
              },
            ],
          },
        }}
      />
    </Suspense>
  );

  const cloudName = process.env.NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME;
  const hasOffers = productListings.length > 0;
  const platformSupportPhoneHref = getSupportPhoneTelHref();
  const platformSupportWhatsappHref = buildWhatsappLink(t("pdp.support.whatsappPrefill"));
  const relatedCardLabels = {
    vendorHeading: t("pdp.related.vendorHeading", { vendor: "{vendor}" }),
    storeHeading: t("pdp.related.storeHeading"),
    similarHeading: t("pdp.related.similarHeading"),
    categoryHeading: t("pdp.related.categoryHeading"),
    loading: t("pdp.related.loading"),
    unavailable: t("pdp.related.unavailable"),
    vendorFallback: t("pdp.related.vendorFallback"),
    noReviews: t("plp.card.noReviews"),
    reviewCount: t.raw("plp.card.reviewCount"),
    quickAdd: t("plp.card.quickAdd"),
    wishlist: t("plp.card.wishlist"),
    mediaEmpty: t("pdp.gallery.empty"),
  };

  const pdpHeader = (
    <header className="flex flex-col gap-1.5" data-testid="pdp-header">
      {product.brand ? (
        <p className="m-0 text-sm font-medium text-text-2">{product.brand}</p>
      ) : null}
      <h1 className="m-0 font-display text-2xl font-bold leading-tight text-text lg:text-[1.75rem]">
        {product.name}
      </h1>
      <Suspense fallback={null}>
        <PdpReviewRatingHeader
          locale={locale}
          productId={product.id}
          productSlug={product.slug}
          t={t}
        />
      </Suspense>
      {product.listing_count > 0 ? (
        <p className="text-sm text-text-2" data-testid="pdp-seller-count">
          {t("pdp.sellerCount", { count: product.listing_count })}
        </p>
      ) : null}
      {product.listing_count > 1 ? (
        <Link
          href={`/${locale}/compare?product=${encodeURIComponent(product.slug)}`}
          className="inline-flex min-h-11 w-fit items-center text-sm font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
          data-testid="pdp-compare-entry"
        >
          {t("comparePage.entryCta")}
        </Link>
      ) : null}
    </header>
  );

  return (
    // Shop layout already provides the page <main> landmark — avoid nesting.
    <div id="pdp-top" className="mx-auto flex w-full max-w-6xl flex-col gap-5 py-2 md:py-4">
      {hasOffers ? (
        <Suspense fallback={null}>
          <PdpProductJsonLd product={product} locale={locale} productId={product.id} />
        </Suspense>
      ) : null}
      <JsonLdScript data={breadcrumbJsonLd} />
      <LazyProductViewTracker
        productId={product.id}
        listingId={selectedListing?.id}
        recent={{
          slug: product.slug,
          name: product.name,
        }}
      />

      <nav aria-label={t("pdp.breadcrumbAria")} className="text-sm text-text-2">
        <ol className="m-0 flex list-none flex-wrap items-center gap-1 p-0">
          <li className="flex min-w-0 items-center gap-1">
            <Link
              href={`/${locale}`}
              className="inline-block min-w-11 truncate rounded-sm text-primary leading-[2.75rem] hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
            >
              {tNav("shop.home")}
            </Link>
            <span className="shrink-0 text-text-3" aria-hidden>
              /
            </span>
          </li>
          {categoryCrumbs.map((crumb) => (
            <li key={crumb.slug} className="flex min-w-0 items-center gap-1">
              <Link
                href={`/${locale}/c/${crumb.slugParts.join("/")}`}
                className="inline-block min-w-11 truncate rounded-sm text-primary leading-[2.75rem] hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
              >
                {crumb.name}
              </Link>
              <span className="shrink-0 text-text-3" aria-hidden>
                /
              </span>
            </li>
          ))}
          <li className="flex min-w-0 items-center gap-1">
            <span className="truncate font-medium text-text" aria-current="page">
              {product.name}
            </span>
          </li>
        </ol>
      </nav>

      {hasOffers ? (
        <PdpInteractiveBody
          locale={locale}
          productId={product.id}
          productSlug={product.slug}
          productImages={images}
          listings={productListings}
          comparisonListings={comparisonListings}
          relatedLabels={relatedCardLabels}
          initialListingId={listingId}
          singleVendor={singleVendor}
          cloudName={cloudName}
          galleryLabels={{
            // Strings only — indicator text is formatted inside the client body
            // (passing a function here caused live digest 1378788464).
            empty: t("pdp.gallery.empty"),
            previous: t("pdp.gallery.previous"),
            next: t("pdp.gallery.next"),
          }}
          buyBoxLabels={{
            priceLabel: t("pdp.buyBox.priceLabel"),
            quantityLabel: t("pdp.buyBox.quantityLabel"),
            buyBoxAriaLabel: t("pdp.buyBox.ariaLabel"),
            decreaseLabel: t("pdp.buyBox.decrease"),
            increaseLabel: t("pdp.buyBox.increase"),
            decreaseSymbol: t("pdp.buyBox.decreaseSymbol"),
            increaseSymbol: t("pdp.buyBox.increaseSymbol"),
            addToCartLabel: t("pdp.buyBox.addToCart"),
            addingToCartLabel: t("pdp.buyBox.addingToCart"),
            addToCartErrorLabel: t("pdp.buyBox.addToCartError"),
            inStockLabel: t("pdp.buyBox.inStock"),
            outOfStockLabel: t("pdp.buyBox.outOfStock"),
            alwaysAvailableLabel: t("pdp.buyBox.alwaysAvailable"),
            singleVendorLabel: t("pdp.buyBox.singleVendor"),
            conditionNewLabel: t("pdp.condition.new"),
            conditionRefurbishedLabel: t("pdp.condition.refurbished"),
            conditionUsedLabel: t("pdp.condition.used"),
            conditionAuthenticityLabel: t("pdp.condition.authenticity"),
          }}
          pickupLabels={{
            heading: t("pdp.buyBox.pickup.heading"),
            selectAria: t("pdp.buyBox.pickup.selectAria"),
            placeholder: t("pdp.buyBox.pickup.placeholder"),
            loading: t("pdp.buyBox.pickup.loading"),
            loadError: t("pdp.buyBox.pickup.loadError"),
            unavailable: t("pdp.buyBox.pickup.unavailable"),
          }}
          comparisonLabels={{
            heading: t("comparison.heading"),
            vendorCount: t.raw("comparison.vendorCount"),
            sortLabel: t("comparison.sortLabel"),
            sortPrice: t("comparison.sortPrice"),
            sortDistance: t("comparison.sortDistance"),
            price: t("comparison.price"),
            condition: t("comparison.condition"),
            distance: t.raw("comparison.distance"),
            vendor: t("comparison.vendor"),
            fulfillment: t("comparison.fulfillment"),
            delivery: t("comparison.delivery"),
            pickup: t("comparison.pickup"),
            selectListing: t("comparison.selectListing"),
            selectedListing: t("comparison.selectedListing"),
            preferredBadge: t("comparison.preferredBadge"),
            noReviews: t("comparison.noReviews"),
            rating: t.raw("comparison.rating"),
            conditionNew: t("comparison.conditionNew"),
            conditionRefurbished: t("comparison.conditionRefurbished"),
            conditionUsed: t("comparison.conditionUsed"),
            usingFallbackLocation: t("comparison.usingFallbackLocation"),
            lowestPriceBadge: t("comparison.lowestPriceBadge"),
            sortTotal: t("comparison.sortTotal"),
            deliveryFeeFree: t("comparison.deliveryFeeFree"),
            deliveryFeePlus: t.raw("comparison.deliveryFeePlus"),
            chipCod: t("comparison.chipCod"),
            chipEscrow: t("comparison.chipEscrow"),
            readyIn: t("comparison.readyIn"),
          }}
          comparisonCodCapNgwee={comparisonCodCapNgwee}
          comparisonCodChipsEnabled={comparisonCodChipsEnabled}
          showCashOnDelivery={payAtDoor}
          vendorLabels={{
            heading: t("pdp.vendor.heading"),
            preferredBadge: t("pdp.vendor.preferredBadge"),
            noReviews: t("pdp.vendor.noReviews"),
            viewStore: t("pdp.vendor.viewStore"),
            verified: t("pdp.value.vendor.verified"),
            memberSince: t.raw("pdp.value.vendor.memberSince"),
          }}
          trustLabels={{
            delivery: t("pdp.trust.delivery"),
            pickup: t("pdp.trust.pickup"),
            returns: t("pdp.trust.returns"),
            returnEligibility: t("pdp.trust.returnEligibility"),
            escrow: t("pdp.trust.escrow"),
          }}
          wishlistLabels={{
            add: t("pdp.buyBox.wishlistAdd"),
            remove: t("pdp.buyBox.wishlistRemove"),
            saved: t("pdp.buyBox.wishlistSaved"),
          }}
          contactVendorEnabled={contactVendorEnabled}
          contactVendorLabels={{
            cta: t("pdp.contactVendor.cta"),
            dialogTitle: t("pdp.contactVendor.dialogTitle"),
            dialogHint: t.raw("pdp.contactVendor.dialogHint"),
            messageLabel: t("pdp.contactVendor.messageLabel"),
            messagePlaceholder: t("pdp.contactVendor.messagePlaceholder"),
            submit: t("pdp.contactVendor.submit"),
            submitting: t("pdp.contactVendor.submitting"),
            cancel: t("pdp.contactVendor.cancel"),
            done: t("pdp.contactVendor.done"),
            successTitle: t("pdp.contactVendor.successTitle"),
            successBody: t("pdp.contactVendor.successBody"),
            successContinued: t("pdp.contactVendor.successContinued"),
            signInPrompt: t("pdp.contactVendor.signInPrompt"),
            signInCta: t("pdp.contactVendor.signInCta"),
            errors: {
              empty: t("pdp.contactVendor.errors.empty"),
              tooLong: t("pdp.contactVendor.errors.tooLong"),
              prohibited: t("pdp.contactVendor.errors.prohibited"),
              rateLimited: t("pdp.contactVendor.errors.rateLimited"),
              ownListing: t("pdp.contactVendor.errors.ownListing"),
              generic: t("pdp.contactVendor.errors.generic"),
              signInRequired: t("pdp.contactVendor.errors.signInRequired"),
            },
          }}
          requestQuoteLabels={{
            cta: t("pdp.requestQuote.cta"),
            dialogTitle: t("pdp.requestQuote.dialogTitle"),
            dialogHint: t.raw("pdp.requestQuote.dialogHint"),
            detailsLabel: t("pdp.requestQuote.detailsLabel"),
            detailsPlaceholder: t("pdp.requestQuote.detailsPlaceholder"),
            submit: t("pdp.requestQuote.submit"),
            submitting: t("pdp.requestQuote.submitting"),
            cancel: t("pdp.requestQuote.cancel"),
            done: t("pdp.requestQuote.done"),
            successTitle: t("pdp.requestQuote.successTitle"),
            successBody: t("pdp.requestQuote.successBody"),
            successContinued: t("pdp.requestQuote.successContinued"),
            signInPrompt: t("pdp.requestQuote.signInPrompt"),
            signInCta: t("pdp.requestQuote.signInCta"),
            errors: {
              empty: t("pdp.requestQuote.errors.empty"),
              tooLong: t("pdp.requestQuote.errors.tooLong"),
              prohibited: t("pdp.requestQuote.errors.prohibited"),
              rateLimited: t("pdp.requestQuote.errors.rateLimited"),
              ownListing: t("pdp.requestQuote.errors.ownListing"),
              generic: t("pdp.requestQuote.errors.generic"),
              signInRequired: t("pdp.requestQuote.errors.signInRequired"),
            },
          }}
          reportListingLabels={{
            cta: t("pdp.reportListing.cta"),
            heading: t("pdp.reportListing.heading"),
            reasonLegend: t("pdp.reportListing.reasonLegend"),
            detailLabel: t("pdp.reportListing.detailLabel"),
            detailPlaceholder: t("pdp.reportListing.detailPlaceholder"),
            submit: t("pdp.reportListing.submit"),
            cancel: t("pdp.reportListing.cancel"),
            success: t("pdp.reportListing.success"),
            signedOut: t("pdp.reportListing.signedOut"),
            error: t("pdp.reportListing.error"),
            rateLimited: t("pdp.reportListing.rateLimited"),
            reasons: [
              {
                value: "counterfeit",
                label: t("pdp.reportListing.reasons.counterfeit"),
              },
              {
                value: "prohibited",
                label: t("pdp.reportListing.reasons.prohibited"),
              },
              { value: "scam", label: t("pdp.reportListing.reasons.scam") },
              {
                value: "misleading",
                label: t("pdp.reportListing.reasons.misleading"),
              },
              { value: "other", label: t("pdp.reportListing.reasons.other") },
            ],
          }}
          platformSupport={
            platformSupportPhoneHref || platformSupportWhatsappHref
              ? {
                  heading: t("pdp.support.heading"),
                  body: t("pdp.support.body"),
                  phoneHref: platformSupportPhoneHref,
                  phoneLabel: platformSupportPhoneHref ? t("pdp.support.phone") : null,
                  whatsappHref: platformSupportWhatsappHref,
                  whatsappLabel: t("pdp.support.whatsapp"),
                }
              : null
          }
          comparePageLabel={t("comparePage.entryCta")}
          headerSlot={pdpHeader}
        />
      ) : (
        <>
          {pdpHeader}
          <NoSellersPanel
            title={t("pdp.noSellers.title")}
            body={t("pdp.noSellers.body")}
            browseLabel={t("pdp.noSellers.browseCta")}
            browseHref={`/${locale}/c/all`}
          />
          {productCategory ? (
            <Suspense fallback={null}>
              <AvailableAlternatives
                category={productCategory.path}
                slug={product.slug}
                locale={locale}
                labels={{ ...relatedCardLabels, heading: relatedCardLabels.similarHeading }}
              />
            </Suspense>
          ) : null}
        </>
      )}

      {offerListingId ? (
        <Suspense fallback={null}>
          <PdpOfferBox
            listingId={offerListingId}
            labels={{
              heading: t("offers.box.heading"),
              itemLine: String(t.raw("offers.box.itemLine")),
              youPay: String(t.raw("offers.box.youPay")),
              youSave: String(t.raw("offers.box.youSave")),
              freeGift: String(t.raw("offers.box.freeGift")),
              badge: {
                bxgy: String(t.raw("offers.badge.bxgy")),
                bundlePercent: String(t.raw("offers.badge.bundlePercent")),
                bundleFixed: t("offers.badge.bundleFixed"),
                buyNPayM: String(t.raw("offers.badge.buyNPayM")),
                freeGift: t("offers.badge.freeGift"),
              },
              addAll: {
                addAll: t("offers.box.addAll"),
                adding: t("offers.box.adding"),
                added: t("offers.box.added"),
                failed: t("offers.box.failed"),
              },
            }}
          />
        </Suspense>
      ) : null}

      <LazyPdpDetailsTabs
        labels={{
          ariaLabel: t("pdp.tabs.ariaLabel"),
          overview: t("pdp.tabs.overview"),
          specs: t("pdp.tabs.specs"),
          reviews: t("pdp.tabs.reviews"),
        }}
        hasOverview={overviewParagraphs.length > 0}
        overviewPanel={
          <LazyAboutThisItem
            paragraphs={overviewParagraphs}
            seeMoreLabel={t("pdp.about.seeMore")}
            seeLessLabel={t("pdp.about.seeLess")}
          />
        }
        specsPanel={
          <LazyPdpSpecTable
            groups={groupSpecRows(specRows, {
              features: t("pdp.specs.groups.features"),
              details: t("pdp.specs.groups.details"),
              measurements: t("pdp.specs.groups.measurements"),
              materials: t("pdp.specs.groups.materials"),
            })}
            emptyLabel={t("pdp.specs.empty")}
            specLabels={{
              keys: {
                warranty: t("pdp.specs.keys.warranty"),
                wattage: t("pdp.specs.keys.wattage"),
                capacity: t("pdp.specs.keys.capacity"),
                model: t("pdp.specs.keys.model"),
                installation_available: t("pdp.specs.keys.installation_available"),
              },
              installationYes: t("pdp.specs.installationYes"),
              installationNo: t("pdp.specs.installationNo"),
            }}
          />
        }
        reviewsPanel={reviewsPanel}
      />

      {storefrontConfig.productQuestionsEnabled ? (
        <LazyProductQuestions productSlug={product.slug} locale={locale} />
      ) : null}

      {/* Founder rule: related items from OTHER shops, not only this one. */}
      {selectedListing ? (
        <Suspense fallback={null}>
          <div id="pdp-similar">
            <OtherShopsRail
              locale={locale}
              vendorSlug={selectedListing.vendor.slug}
              lead="product"
              focusProductSlug={product.slug}
            />
          </div>
        </Suspense>
      ) : null}
    </div>
  );
}
