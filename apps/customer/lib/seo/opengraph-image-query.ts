import { normalizeShopSlug } from "../../app/[locale]/(marketing)/verify/_lib/public-vendor-trust";

export const OG_IMAGE_PAGE_TYPES = ["home", "shop", "service", "event", "product"] as const;

export type OgImagePageType = (typeof OG_IMAGE_PAGE_TYPES)[number];

/** Product/event catalog slugs: 80-char base plus collision suffix (`-99` or `-{hex8}`). */
export const OG_CATALOG_SLUG_MAX_LENGTH = 89;

const CATALOG_SLUG_PATTERN = /^[\p{L}\p{N}_]+(?:-[\p{L}\p{N}_]+)*$/u;

const SERVICE_UUID_SLUG_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function isOgImagePageType(value: string): value is OgImagePageType {
  return (OG_IMAGE_PAGE_TYPES as readonly string[]).includes(value);
}

function normalizePathSafeSlug(raw: string | null | undefined): string | null {
  if (typeof raw !== "string") return null;
  const trimmed = raw.trim();
  if (!trimmed || trimmed.includes("?") || trimmed.includes("#") || trimmed.includes("/")) {
    return null;
  }
  return trimmed;
}

/** Mirrors `services/api` product & event `_slugify` (unicode word chars, hyphen-separated). */
function normalizeCatalogListingSlug(raw: string | null | undefined): string | null {
  const trimmed = normalizePathSafeSlug(raw);
  if (!trimmed) return null;
  const cleaned = trimmed.toLowerCase();
  if (cleaned.length > OG_CATALOG_SLUG_MAX_LENGTH || !CATALOG_SLUG_PATTERN.test(cleaned)) {
    return null;
  }
  return cleaned;
}

/** Public service detail URLs use the service UUID as the slug segment. */
function normalizeServiceSlug(raw: string | null | undefined): string | null {
  const trimmed = normalizePathSafeSlug(raw);
  if (!trimmed) return null;
  if (!SERVICE_UUID_SLUG_PATTERN.test(trimmed)) return null;
  return trimmed.toLowerCase();
}

export function normalizeOgImageSlug(
  raw: string | null | undefined,
  type: Exclude<OgImagePageType, "home">,
): string | null {
  switch (type) {
    case "shop":
      return normalizeShopSlug(raw);
    case "product":
    case "event":
      return normalizeCatalogListingSlug(raw);
    case "service":
      return normalizeServiceSlug(raw);
    default:
      return null;
  }
}

export type ParsedOgImageQuery =
  | { kind: "home" }
  | { kind: "entity"; type: Exclude<OgImagePageType, "home">; slug: string }
  | { kind: "invalid" };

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
