export const OG_IMAGE_PAGE_TYPES = ["home", "shop", "service", "event", "product"] as const;

export type OgImagePageType = (typeof OG_IMAGE_PAGE_TYPES)[number];

type EntityOgType = Exclude<OgImagePageType, "home">;

/** Vendor directory slug contract (`vendor_profile.SLUG_PATTERN`, max 80). */
const SHOP_SLUG_MAX_LENGTH = 80;
const SHOP_SLUG_PATTERN = /^[a-z0-9-]+$/;

/**
 * Product/event public slugs (`vendor_listings._slugify` / `organiser_events._slugify`):
 * Unicode word chars, digits, underscore, hyphen; base up to 80 plus collision suffixes.
 */
export const CATALOG_SLUG_MAX_LENGTH = 120;
const CATALOG_SLUG_PATTERN = /^[\p{L}\p{N}_-]+$/u;

const SERVICE_SLUG_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export function isOgImagePageType(value: string): value is OgImagePageType {
  return (OG_IMAGE_PAGE_TYPES as readonly string[]).includes(value);
}

function hasUnsafeSlugChars(value: string): boolean {
  return value.includes("?") || value.includes("#") || value.includes("/");
}

function normalizeShopSlug(raw: string): string | null {
  const cleaned = raw.trim().toLowerCase();
  if (
    hasUnsafeSlugChars(cleaned) ||
    cleaned.length < 2 ||
    cleaned.length > SHOP_SLUG_MAX_LENGTH ||
    !SHOP_SLUG_PATTERN.test(cleaned)
  ) {
    return null;
  }
  return cleaned;
}

function normalizeCatalogSlug(raw: string): string | null {
  const cleaned = raw.trim();
  if (
    hasUnsafeSlugChars(cleaned) ||
    cleaned.length < 1 ||
    cleaned.length > CATALOG_SLUG_MAX_LENGTH ||
    !CATALOG_SLUG_PATTERN.test(cleaned)
  ) {
    return null;
  }
  return cleaned;
}

function normalizeServiceSlug(raw: string): string | null {
  const cleaned = raw.trim();
  if (hasUnsafeSlugChars(cleaned) || !SERVICE_SLUG_PATTERN.test(cleaned)) {
    return null;
  }
  return cleaned.toLowerCase();
}

export function normalizeOgImageSlug(
  raw: string | null | undefined,
  type: EntityOgType,
): string | null {
  if (typeof raw !== "string") return null;
  switch (type) {
    case "shop":
      return normalizeShopSlug(raw);
    case "product":
    case "event":
      return normalizeCatalogSlug(raw);
    case "service":
      return normalizeServiceSlug(raw);
    default:
      return null;
  }
}

export type ParsedOgImageQuery =
  { kind: "home" } | { kind: "entity"; type: EntityOgType; slug: string } | { kind: "invalid" };

/**
 * Reads only `type` and `slug` from the query string. Every other param is ignored.
 */
export function parseOgImageQuery(searchParams: URLSearchParams): ParsedOgImageQuery {
  const rawType = searchParams.get("type")?.trim().toLowerCase() ?? "";
  if (!rawType) {
    return { kind: "invalid" };
  }
  if (!isOgImagePageType(rawType)) {
    return { kind: "invalid" };
  }
  if (rawType === "home") {
    return { kind: "home" };
  }
  const slug = normalizeOgImageSlug(searchParams.get("slug"), rawType);
  if (!slug) {
    return { kind: "invalid" };
  }
  return { kind: "entity", type: rawType, slug };
}

export function buildOgImageRelativeUrl(
  locale: string,
  params: { type: OgImagePageType; slug?: string },
): string {
  const search = new URLSearchParams({ type: params.type });
  if (params.slug) {
    search.set("slug", params.slug);
  }
  return `/${locale}/opengraph-image?${search.toString()}`;
}
