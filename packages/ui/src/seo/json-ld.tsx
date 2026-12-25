import { DEFAULT_LOCALE, resolveSeoAlternateLocales } from "@vergeo/i18n";

import type { Metadata } from "next";

const PRODUCTION_SITE_URL = "https://vergeo5.com";
const DEV_SITE_URL = "http://localhost:3000";

/**
 * Canonical site origin for metadata, sitemap, robots and JSON-LD.
 *
 * `NEXT_PUBLIC_SITE_URL` always wins. Without it, only the production plane (or an
 * unset plane, i.e. today's behaviour) may emit the production origin: staging /
 * preview builds use the deployment's own origin (`VERCEL_URL`) and development
 * uses localhost, so non-production pages never advertise vergeo5.com URLs.
 * Direct `process.env.X` reads so Next.js can inline the public ones.
 */
export function getSiteUrl(): string {
  const configured = process.env.NEXT_PUBLIC_SITE_URL?.trim();
  if (configured) {
    return configured;
  }
  const plane = (process.env.NEXT_PUBLIC_DEPLOYMENT_PLANE ?? "").trim().toLowerCase();
  if (plane === "staging" || plane === "preview") {
    const vercelHost = process.env.VERCEL_URL?.trim();
    return vercelHost ? `https://${vercelHost}` : DEV_SITE_URL;
  }
  if (plane === "development") {
    return DEV_SITE_URL;
  }
  return PRODUCTION_SITE_URL;
}

function cloudinaryImageUrl(publicId: string, cloudName: string, width = 960): string {
  const safeId = publicId.trim().replace(/^https?:\/\//i, "");
  return `https://res.cloudinary.com/${cloudName}/image/upload/f_auto,q_auto,w_${width}/${safeId}`;
}

export function resolveCloudinaryImageUrls(publicIds: string[]): string[] {
  const cloudName = process.env.NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME;
  if (!cloudName) {
    return [];
  }
  return publicIds.map((publicId) => cloudinaryImageUrl(publicId, cloudName));
}

function assertIntegerNgwee(ngwee: number): number {
  if (!Number.isInteger(ngwee)) {
    throw new TypeError(`ngwee must be an integer, received ${ngwee}`);
  }
  return ngwee;
}

/**
 * Exact ngwee → decimal-major ZMW string for schema.org Offer.price (no float math).
 * @example ngweeToZmwDecimal(123456) → "1234.56"
 */
export function ngweeToZmwDecimal(ngwee: number): string {
  const integerNgwee = assertIntegerNgwee(ngwee);
  const negative = integerNgwee < 0;
  const absolute = Math.abs(integerNgwee);
  const major = Math.floor(absolute / 100);
  const minor = absolute % 100;
  const formatted = `${major}.${minor.toString().padStart(2, "0")}`;
  return negative ? `-${formatted}` : formatted;
}

/** Strip query string and hash from a path or URL fragment used for canonicals. */
export function stripCanonicalParams(pathOrUrl: string): string {
  const withoutHash = pathOrUrl.split("#")[0] ?? pathOrUrl;
  const withoutQuery = withoutHash.split("?")[0] ?? withoutHash;
  return withoutQuery;
}

/**
 * Build a locale-prefixed shop canonical path (no query/filter params).
 * Each locale self-canonicals; cross-locale discovery uses hreflang alternates.
 */
export function buildLocaleCanonical(locale: string, ...segments: string[]): string {
  const cleaned = segments
    .flatMap((segment) => segment.split("/"))
    .map((part) => part.trim())
    .filter((part) => part.length > 0);
  const suffix = cleaned.length > 0 ? `/${cleaned.join("/")}` : "";
  return stripCanonicalParams(`/${locale}${suffix}`);
}

export type CanonicalAlternatesOptions = {
  /**
   * Locales that actually serve this page (route availability).
   * Always intersected with `SEO_INDEXABLE_LOCALES` — unapproved locales
   * (currently bem/nya pending native review) are never advertised.
   * Defaults to the SEO-published set.
   */
  availableLocales?: readonly string[];
  /** Locale used for `x-default` (defaults to DEFAULT_LOCALE when SEO-published). */
  defaultLocale?: string;
};

/**
 * Canonical + hreflang alternates (including `x-default`).
 * Absolute URLs in `languages` so crawlers resolve hreflang correctly.
 *
 * Self-canonical always uses the request locale (routes stay reachable).
 * Hreflang / x-default only include SEO-published locales (CUST-SEO-02).
 */
export function buildCanonicalAlternates(
  locale: string,
  ...args: [...segments: string[], options: CanonicalAlternatesOptions] | string[]
): NonNullable<Metadata["alternates"]> {
  const last = args[args.length - 1];
  const hasOptions = typeof last === "object" && last !== null && !Array.isArray(last);
  const options = hasOptions ? (last as CanonicalAlternatesOptions) : undefined;
  const segments = (hasOptions ? args.slice(0, -1) : args) as string[];

  const locales = resolveSeoAlternateLocales(options?.availableLocales);
  const preferredDefault = options?.defaultLocale ?? DEFAULT_LOCALE;
  const xDefaultLocale = locales.includes(preferredDefault)
    ? preferredDefault
    : (locales[0] ?? preferredDefault);

  const languages: Record<string, string> = {};
  for (const loc of locales) {
    languages[loc] = buildAbsoluteUrl(buildLocaleCanonical(loc, ...segments));
  }
  if (locales.length > 0) {
    languages["x-default"] = buildAbsoluteUrl(buildLocaleCanonical(xDefaultLocale, ...segments));
  }

  return {
    canonical: buildLocaleCanonical(locale, ...segments),
    languages,
  };
}

export function buildAbsoluteUrl(path: string): string {
  const base = getSiteUrl().replace(/\/$/, "");
  const normalized = path.startsWith("/") ? path : `/${path}`;
  return `${base}${normalized}`;
}

export type JsonLdOfferInput = {
  priceNgwee: number;
  inStock: boolean;
  sellerName: string;
  url?: string;
};

export type JsonLdAggregateRatingInput = {
  ratingValue: number;
  reviewCount: number;
};

export type JsonLdProductInput = {
  name: string;
  slug: string;
  locale: string;
  brand?: string | null;
  description?: string;
  imageUrls?: string[];
  sku?: string;
  offers: JsonLdOfferInput[];
  aggregateRating?: JsonLdAggregateRatingInput | null;
};

export type JsonLdLocalBusinessInput = {
  name: string;
  slug: string;
  locale: string;
  description?: string | null;
  logoUrl?: string | null;
  landmark?: string | null;
  lat?: number | null;
  lng?: number | null;
  aggregateRating?: JsonLdAggregateRatingInput | null;
};

export type JsonLdEventInstanceInput = {
  startsAt: string;
};

export type JsonLdEventTicketInput = {
  name: string;
  priceNgwee: number;
  isFree: boolean;
  isSoldOut: boolean;
};

export type JsonLdEventInput = {
  name: string;
  slug: string;
  locale: string;
  description?: string | null;
  venue?: string | null;
  landmark?: string | null;
  lat?: number | null;
  lng?: number | null;
  imageUrls?: string[];
  instances: JsonLdEventInstanceInput[];
  ticketTypes: JsonLdEventTicketInput[];
  organiserName: string;
  isFree: boolean;
};

export type JsonLdBreadcrumbItem = {
  name: string;
  path: string;
};

export function buildOffer(input: JsonLdOfferInput): Record<string, unknown> {
  return {
    "@type": "Offer",
    priceCurrency: "ZMW",
    price: ngweeToZmwDecimal(input.priceNgwee),
    availability: input.inStock ? "https://schema.org/InStock" : "https://schema.org/OutOfStock",
    seller: {
      "@type": "Organization",
      name: input.sellerName,
    },
    ...(input.url ? { url: input.url } : {}),
  };
}

export function buildAggregateRating(input: JsonLdAggregateRatingInput): Record<string, unknown> {
  return {
    "@type": "AggregateRating",
    ratingValue: input.ratingValue,
    reviewCount: input.reviewCount,
    bestRating: 5,
    worstRating: 1,
  };
}

/**
 * True when Product JSON-LD has the real fields Google needs — name, image,
 * and at least one Offer with price / currency / availability / seller.
 * Callers must not invent ratings, review counts, or delivery promises.
 */
export function canBuildProductJsonLd(input: JsonLdProductInput): boolean {
  if (!input.name.trim() || !input.slug.trim()) {
    return false;
  }
  if (!input.imageUrls || input.imageUrls.length === 0) {
    return false;
  }
  if (!input.offers || input.offers.length === 0) {
    return false;
  }
  return input.offers.every(
    (offer) =>
      Number.isInteger(offer.priceNgwee) &&
      typeof offer.sellerName === "string" &&
      offer.sellerName.trim().length > 0,
  );
}

export function buildAggregateOffer(
  offers: JsonLdOfferInput[],
  productUrl: string,
): Record<string, unknown> {
  const integerPrices = offers.map((offer) => assertIntegerNgwee(offer.priceNgwee));
  const lowNgwee = integerPrices.reduce(
    (lowest, price) => Math.min(lowest, price),
    integerPrices[0] ?? 0,
  );
  const highNgwee = integerPrices.reduce(
    (highest, price) => Math.max(highest, price),
    integerPrices[0] ?? 0,
  );
  const anyInStock = offers.some((offer) => offer.inStock);

  return {
    "@type": "AggregateOffer",
    priceCurrency: "ZMW",
    lowPrice: ngweeToZmwDecimal(lowNgwee),
    highPrice: ngweeToZmwDecimal(highNgwee),
    offerCount: offers.length,
    availability: anyInStock ? "https://schema.org/InStock" : "https://schema.org/OutOfStock",
    url: productUrl,
  };
}

export function buildProductJsonLd(input: JsonLdProductInput): Record<string, unknown> {
  const productUrl = buildAbsoluteUrl(buildLocaleCanonical(input.locale, "p", input.slug));
  const offers =
    input.offers.length === 1
      ? buildOffer({
          ...input.offers[0]!,
          url: input.offers[0]?.url ?? productUrl,
        })
      : buildAggregateOffer(input.offers, productUrl);

  return {
    "@context": "https://schema.org",
    "@type": "Product",
    name: input.name,
    url: productUrl,
    ...(input.description ? { description: input.description } : {}),
    ...(input.brand ? { brand: { "@type": "Brand", name: input.brand } } : {}),
    ...(input.imageUrls && input.imageUrls.length > 0 ? { image: input.imageUrls } : {}),
    ...(input.sku ? { sku: input.sku } : {}),
    ...(input.aggregateRating
      ? { aggregateRating: buildAggregateRating(input.aggregateRating) }
      : {}),
    offers,
  };
}

export type JsonLdOrganizationInput = {
  name: string;
  url?: string;
  logoUrl?: string | null;
  description?: string | null;
};

export type JsonLdWebSiteInput = {
  name: string;
  /** Absolute site origin or locale home; defaults to getSiteUrl(). */
  url?: string;
  /**
   * Absolute SearchAction urlTemplate including `{search_term_string}`.
   * Omit when the site has no public search URL.
   */
  searchUrlTemplate?: string;
};

/** Organization JSON-LD from real brand fields only (no fabricated socials/logos). */
export function buildOrganizationJsonLd(input: JsonLdOrganizationInput): Record<string, unknown> {
  const url = input.url ?? getSiteUrl();
  return {
    "@context": "https://schema.org",
    "@type": "Organization",
    name: input.name,
    url,
    ...(input.logoUrl ? { logo: input.logoUrl } : {}),
    ...(input.description ? { description: input.description } : {}),
  };
}

/** WebSite JSON-LD with optional SearchAction (real search URL only). */
export function buildWebSiteJsonLd(input: JsonLdWebSiteInput): Record<string, unknown> {
  const url = input.url ?? getSiteUrl();
  return {
    "@context": "https://schema.org",
    "@type": "WebSite",
    name: input.name,
    url,
    ...(input.searchUrlTemplate
      ? {
          potentialAction: {
            "@type": "SearchAction",
            target: {
              "@type": "EntryPoint",
              urlTemplate: input.searchUrlTemplate,
            },
            "query-input": "required name=search_term_string",
          },
        }
      : {}),
  };
}

/** Default-locale search urlTemplate for WebSite/SearchAction. */
export function buildSearchActionUrlTemplate(locale: string = DEFAULT_LOCALE): string {
  const path = buildLocaleCanonical(locale, "search");
  return `${buildAbsoluteUrl(path)}?q={search_term_string}`;
}

export function buildLocalBusinessJsonLd(input: JsonLdLocalBusinessInput): Record<string, unknown> {
  const pageUrl = buildAbsoluteUrl(buildLocaleCanonical(input.locale, "v", input.slug));

  return {
    "@context": "https://schema.org",
    "@type": "LocalBusiness",
    name: input.name,
    url: pageUrl,
    ...(input.description ? { description: input.description } : {}),
    ...(input.logoUrl ? { image: input.logoUrl } : {}),
    ...(input.landmark
      ? {
          address: {
            "@type": "PostalAddress",
            streetAddress: input.landmark,
            addressLocality: "Lusaka",
            addressCountry: "ZM",
          },
        }
      : {}),
    ...(input.lat != null && input.lng != null
      ? {
          geo: {
            "@type": "GeoCoordinates",
            latitude: input.lat,
            longitude: input.lng,
          },
        }
      : {}),
    ...(input.aggregateRating
      ? { aggregateRating: buildAggregateRating(input.aggregateRating) }
      : {}),
  };
}

export function buildEventJsonLd(input: JsonLdEventInput): Record<string, unknown> {
  const pageUrl = buildAbsoluteUrl(buildLocaleCanonical(input.locale, "e", input.slug));
  const sortedInstances = [...input.instances].sort(
    (left, right) => new Date(left.startsAt).getTime() - new Date(right.startsAt).getTime(),
  );
  const primaryInstance = sortedInstances[0];

  const offers = input.isFree
    ? [
        {
          "@type": "Offer",
          price: "0",
          priceCurrency: "ZMW",
          availability: "https://schema.org/InStock",
          url: pageUrl,
        },
      ]
    : input.ticketTypes
        .filter((ticket) => !ticket.isFree)
        .map((ticket) => ({
          "@type": "Offer",
          name: ticket.name,
          price: ngweeToZmwDecimal(ticket.priceNgwee),
          priceCurrency: "ZMW",
          availability: ticket.isSoldOut
            ? "https://schema.org/SoldOut"
            : "https://schema.org/InStock",
          url: pageUrl,
        }));

  return {
    "@context": "https://schema.org",
    "@type": "Event",
    name: input.name,
    url: pageUrl,
    ...(input.description ? { description: input.description } : {}),
    ...(primaryInstance ? { startDate: primaryInstance.startsAt } : {}),
    ...(input.imageUrls && input.imageUrls.length > 0 ? { image: input.imageUrls } : {}),
    ...(input.venue || input.landmark
      ? {
          location: {
            "@type": "Place",
            ...(input.venue ? { name: input.venue } : {}),
            ...(input.landmark
              ? {
                  address: {
                    "@type": "PostalAddress",
                    streetAddress: input.landmark,
                    addressLocality: "Lusaka",
                    addressCountry: "ZM",
                  },
                }
              : {}),
            ...(input.lat != null && input.lng != null
              ? {
                  geo: {
                    "@type": "GeoCoordinates",
                    latitude: input.lat,
                    longitude: input.lng,
                  },
                }
              : {}),
          },
        }
      : {}),
    organizer: {
      "@type": "Organization",
      name: input.organiserName,
    },
    ...(offers.length > 0 ? { offers: offers.length === 1 ? offers[0] : offers } : {}),
  };
}

export function buildBreadcrumbListJsonLd(
  locale: string,
  items: JsonLdBreadcrumbItem[],
): Record<string, unknown> {
  return {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    itemListElement: items.map((item, index) => ({
      "@type": "ListItem",
      position: index + 1,
      name: item.name,
      item: buildAbsoluteUrl(buildLocaleCanonical(locale, ...item.path.split("/"))),
    })),
  };
}

/**
 * Serialise structured data for placement inside a `<script>` element.
 *
 * `JSON.stringify` alone is not safe there: text containing `</script>` (or `<!--`)
 * would end the element early and let the rest run as page markup. We escape
 * `<`, `>` and `&` as JSON unicode escapes, plus U+2028/U+2029 (line separators that
 * older script parsers treat as newlines). A JSON parser reads the escaped text back
 * to exactly the same values, so search engines see identical data.
 */
export function serializeJsonLd(data: unknown): string {
  return JSON.stringify(data)
    .replace(/</g, "\\u003c")
    .replace(/>/g, "\\u003e")
    .replace(/&/g, "\\u0026")
    .replace(/\u2028/g, "\\u2028")
    .replace(/\u2029/g, "\\u2029");
}

export function JsonLdScript({
  data,
}: {
  data: Record<string, unknown> | Record<string, unknown>[];
}) {
  return (
    <script
      type="application/ld+json"
      dangerouslySetInnerHTML={{ __html: serializeJsonLd(data) }}
    />
  );
}
