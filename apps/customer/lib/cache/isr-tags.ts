import { LOCALES } from "@vergeo/i18n";

/** Allowed ISR tag prefixes for on-demand revalidation (F2). */
export const ISR_TAG_PREFIXES = ["listing:", "product:", "vendor:", "category:"] as const;

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export function listingTag(id: string): string {
  return `listing:${id}`;
}

/** Product catalog canonical id (UUID) or slug segment used in `p/[slug]`. */
export function productTag(canonicalIdOrSlug: string): string {
  return `product:${canonicalIdOrSlug}`;
}

export function vendorTag(idOrSlug: string): string {
  return `vendor:${idOrSlug}`;
}

export function categoryTag(id: string): string {
  return `category:${id}`;
}

export function isAllowedIsrTag(tag: string): boolean {
  if (typeof tag !== "string" || tag.length === 0 || tag.length > 128) {
    return false;
  }
  if (tag.includes("..") || tag.includes("\0")) {
    return false;
  }
  return ISR_TAG_PREFIXES.some((prefix) => tag.startsWith(prefix));
}

export function isUuidLike(value: string): boolean {
  return UUID_RE.test(value);
}

/** Revalidate vendor storefront paths when the tag suffix is a shop slug (not uuid). */
export function vendorSlugFromVendorTag(tag: string): string | null {
  if (!tag.startsWith("vendor:")) {
    return null;
  }
  const suffix = tag.slice("vendor:".length);
  if (!suffix || isUuidLike(suffix)) {
    return null;
  }
  return suffix;
}

export function vendorStorefrontPathsForSlug(vendorSlug: string): string[] {
  return LOCALES.map((locale) => `/${locale}/v/${encodeURIComponent(vendorSlug)}`);
}
