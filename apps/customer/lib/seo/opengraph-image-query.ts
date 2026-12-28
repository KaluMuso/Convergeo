export const OG_IMAGE_PAGE_TYPES = ["home", "shop", "service", "event", "product"] as const;

export type OgImagePageType = (typeof OG_IMAGE_PAGE_TYPES)[number];

/** Same rules as public shop slugs on /verify. */
export const OG_IMAGE_SLUG_MAX_LENGTH = 64;
const SLUG_PATTERN = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;

export function isOgImagePageType(value: string): value is OgImagePageType {
  return (OG_IMAGE_PAGE_TYPES as readonly string[]).includes(value);
}

export function normalizeOgImageSlug(raw: string | null | undefined): string | null {
  if (typeof raw !== "string") return null;
  const cleaned = raw.trim().toLowerCase();
  if (!cleaned || cleaned.length > OG_IMAGE_SLUG_MAX_LENGTH || !SLUG_PATTERN.test(cleaned)) {
    return null;
  }
  return cleaned;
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
  const slug = normalizeOgImageSlug(searchParams.get("slug"));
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
