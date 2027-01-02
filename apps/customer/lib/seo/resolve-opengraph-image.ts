import { formatK } from "../../../../packages/i18n/src/format/money";

import { fetchEventDetail } from "../../app/[locale]/(shop)/_components/detail-fetch/fetch-event";
import { fetchServiceDetail } from "../../app/[locale]/(shop)/_components/detail-fetch/fetch-service";
import {
  fetchVendorProfile,
  VendorRateLimitedError,
} from "../../app/[locale]/(shop)/_components/detail-fetch/fetch-vendor";
import {
  fetchProduct,
  type Listing,
  type ProductDetail,
} from "../../app/[locale]/(shop)/_components/pdp/fetch-product";

import type { ParsedOgImageQuery } from "./opengraph-image-query";

export type ResolvedOgImageFields = {
  name: string;
  price: string | null;
};

function lowestListingPriceNgwee(listings: Listing[]): number | null {
  if (listings.length === 0) return null;
  return listings.reduce(
    (lowest, listing) => Math.min(lowest, listing.price_ngwee),
    listings[0]?.price_ngwee ?? Number.POSITIVE_INFINITY,
  );
}

function productFields(data: ProductDetail): ResolvedOgImageFields {
  const minPrice = lowestListingPriceNgwee(data.listings);
  return {
    name: data.name,
    price: minPrice !== null ? formatK(minPrice) : null,
  };
}

async function resolveProduct(slug: string): Promise<ResolvedOgImageFields | null> {
  const result = await fetchProduct(slug);
  if (result.kind === "product") {
    return productFields(result.data);
  }
  if (result.kind === "redirect") {
    const redirected = await fetchProduct(result.slug);
    if (redirected.kind === "product") {
      return productFields(redirected.data);
    }
  }
  return null;
}

async function resolveShop(slug: string): Promise<ResolvedOgImageFields | null> {
  try {
    const result = await fetchVendorProfile(slug);
    if (result.kind === "vendor") {
      const vendor = result.data.vendor as { display_name?: string } | undefined;
      const name = typeof vendor?.display_name === "string" ? vendor.display_name.trim() : "";
      if (!name) return null;
      return { name, price: null };
    }
    if (result.kind === "redirect") {
      return resolveShop(result.slug);
    }
  } catch (error) {
    if (error instanceof VendorRateLimitedError) {
      return null;
    }
    throw error;
  }
  return null;
}

async function resolveService(slug: string): Promise<ResolvedOgImageFields | null> {
  const result = await fetchServiceDetail(slug);
  if (result.kind !== "service") return null;
  const service = result.data;
  const name = service.title.trim();
  if (!name) return null;
  return {
    name,
    price:
      service.from_price_ngwee !== null && !service.is_free
        ? formatK(service.from_price_ngwee)
        : null,
  };
}

async function resolveEvent(slug: string): Promise<ResolvedOgImageFields | null> {
  const result = await fetchEventDetail(slug, { privateGate: false, accessProof: null });
  if (result.kind !== "event") return null;
  const event = result.data;
  const name = event.title.trim();
  if (!name) return null;
  return {
    name,
    price: !event.is_free && event.min_price_ngwee !== null ? formatK(event.min_price_ngwee) : null,
  };
}

/**
 * Loads share-card text from the same public catalog reads as the customer pages.
 * Returns null to render the plain Convergeo card.
 */
export async function resolveOpenGraphImageFields(
  query: ParsedOgImageQuery,
): Promise<ResolvedOgImageFields | null> {
  if (query.kind === "invalid" || query.kind === "home") {
    return null;
  }

  switch (query.type) {
    case "product":
      return resolveProduct(query.slug);
    case "shop":
      return resolveShop(query.slug);
    case "service":
      return resolveService(query.slug);
    case "event":
      return resolveEvent(query.slug);
    default:
      return null;
  }
}
