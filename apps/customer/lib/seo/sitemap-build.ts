/**
 * Sitemap chunk builders + XML serializers for the customer public sitemap.
 *
 * Next.js `generateSitemaps()` emits `/sitemap/{id}.xml` chunks but does not
 * reliably emit a root `/sitemap.xml` index (vercel/next.js#77304). Route
 * handlers under `app/sitemap.xml` and `app/sitemap/[id]` call into this module
 * so robots can keep advertising `/sitemap.xml`.
 */

import { buildAbsoluteUrl, buildLocaleCanonical, getSiteUrl } from "@vergeo/ui/src/seo/json-ld";

import { getStorefrontAvailability } from "../storefront-availability";

import { coerceSitemapId, sitemapLocales, SITEMAP_STATIC_SEGMENTS } from "./sitemap-eligibility";
import { fetchEventSitemapSlugs } from "./sitemap-events";
import {
  fetchCategorySitemapEntries,
  fetchProductSitemapSlugs,
  fetchServiceSitemapSlugs,
  fetchVendorSitemapSlugs,
} from "./sitemap-sources";

import type { MetadataRoute } from "next";

export const SITEMAP_CHUNK_SIZE = 5000;

export type SitemapUrlEntry = MetadataRoute.Sitemap[number];

type ChunkKind =
  | { type: "static" }
  | { type: "products"; index: number }
  | { type: "vendors" }
  | { type: "events" }
  | { type: "categories" }
  | { type: "services" };

type SitemapManifest = {
  chunkIds: number[];
  chunkKinds: Map<number, ChunkKind>;
};

let manifestPromise: Promise<SitemapManifest> | null = null;
let productSlugsPromise: Promise<string[]> | null = null;

/** Escape text for XML element / attribute content. */
export function escapeXml(value: string): string {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&apos;");
}

/** Strip an optional `.xml` suffix from a dynamic route segment (`0.xml` → `0`). */
export function parseSitemapChunkSegment(raw: string): number | null {
  const trimmed = raw.trim();
  const withoutExt = trimmed.toLowerCase().endsWith(".xml")
    ? trimmed.slice(0, -".xml".length)
    : trimmed;
  return coerceSitemapId(withoutExt);
}

function sitemapEntry(
  locale: string,
  options: {
    lastModified?: Date;
    changeFrequency?: SitemapUrlEntry["changeFrequency"];
    priority?: number;
  },
  ...segments: string[]
): SitemapUrlEntry {
  const path = buildLocaleCanonical(locale, ...segments);
  return {
    url: buildAbsoluteUrl(path),
    lastModified: options.lastModified ?? new Date(),
    changeFrequency: options.changeFrequency ?? (segments.length === 0 ? "daily" : "weekly"),
    priority: options.priority ?? (segments.length === 0 ? 1 : segments[0] === "p" ? 0.8 : 0.6),
  };
}

async function getProductSlugs(): Promise<string[]> {
  if (!productSlugsPromise) {
    productSlugsPromise = fetchProductSitemapSlugs();
  }
  return productSlugsPromise;
}

async function getSitemapManifest(): Promise<SitemapManifest> {
  if (!manifestPromise) {
    manifestPromise = (async () => {
      const availability = await getStorefrontAvailability();
      const [productSlugs, vendorSlugs, categoryEntries, eventSlugs, serviceSlugs] =
        await Promise.all([
          getProductSlugs(),
          fetchVendorSitemapSlugs(),
          fetchCategorySitemapEntries(),
          availability.events ? fetchEventSitemapSlugs() : Promise.resolve([]),
          availability.services ? fetchServiceSitemapSlugs() : Promise.resolve([]),
        ]);

      const productChunkCount =
        productSlugs.length === 0 ? 0 : Math.ceil(productSlugs.length / SITEMAP_CHUNK_SIZE);
      const indexableCategories = categoryEntries.filter((row) => row.path !== "all");

      const chunkIds: number[] = [0];
      const chunkKinds = new Map<number, ChunkKind>([[0, { type: "static" }]]);
      let nextId = 1;

      for (let index = 0; index < productChunkCount; index += 1) {
        chunkIds.push(nextId);
        chunkKinds.set(nextId, { type: "products", index });
        nextId += 1;
      }
      if (vendorSlugs.length > 0) {
        chunkIds.push(nextId);
        chunkKinds.set(nextId, { type: "vendors" });
        nextId += 1;
      }
      if (availability.events && eventSlugs.length > 0) {
        chunkIds.push(nextId);
        chunkKinds.set(nextId, { type: "events" });
        nextId += 1;
      }
      if (indexableCategories.length > 0) {
        chunkIds.push(nextId);
        chunkKinds.set(nextId, { type: "categories" });
        nextId += 1;
      }
      if (availability.services && serviceSlugs.length > 0) {
        chunkIds.push(nextId);
        chunkKinds.set(nextId, { type: "services" });
      }

      return { chunkIds, chunkKinds };
    })();
  }
  return manifestPromise;
}

/** Numeric chunk ids that should be listed in the sitemap index. */
export async function listSitemapChunkIds(): Promise<number[]> {
  const { chunkIds } = await getSitemapManifest();
  return chunkIds;
}

/** Absolute `/sitemap/{id}.xml` URLs for the sitemap index. */
export async function listSitemapChunkUrls(siteUrl: string = getSiteUrl()): Promise<string[]> {
  const base = siteUrl.replace(/\/$/, "");
  const ids = await listSitemapChunkIds();
  return ids.map((id) => `${base}/sitemap/${id}.xml`);
}

/**
 * Build one chunk's urlset entries. Returns `null` when the id is outside the
 * current manifest (caller should 404).
 */
export async function buildSitemapChunk(id: number): Promise<SitemapUrlEntry[] | null> {
  const { chunkIds, chunkKinds } = await getSitemapManifest();
  if (!chunkIds.includes(id)) {
    return null;
  }

  const kind = chunkKinds.get(id);
  if (!kind) {
    return null;
  }

  const availability = await getStorefrontAvailability();

  if (kind.type === "static") {
    const categoryEntries = await fetchCategorySitemapEntries();
    const hasPublicCategories = categoryEntries.some((row) => row.path !== "all");
    const entries: SitemapUrlEntry[] = [];
    for (const locale of sitemapLocales()) {
      for (const segment of SITEMAP_STATIC_SEGMENTS) {
        if (segment === "categories" && !hasPublicCategories) {
          continue;
        }
        if (
          (segment === "services" && !availability.services) ||
          (segment === "events" && !availability.events)
        ) {
          continue;
        }
        entries.push(segment ? sitemapEntry(locale, {}, segment) : sitemapEntry(locale, {}));
      }
    }
    return entries;
  }

  if (kind.type === "products") {
    const productSlugs = await getProductSlugs();
    const start = kind.index * SITEMAP_CHUNK_SIZE;
    const chunk = productSlugs.slice(start, start + SITEMAP_CHUNK_SIZE);
    const entries: SitemapUrlEntry[] = [];
    for (const locale of sitemapLocales()) {
      for (const slug of chunk) {
        entries.push(sitemapEntry(locale, {}, "p", slug));
      }
    }
    return entries;
  }

  if (kind.type === "vendors") {
    const vendorSlugs = await fetchVendorSitemapSlugs();
    const entries: SitemapUrlEntry[] = [];
    for (const locale of sitemapLocales()) {
      for (const slug of vendorSlugs) {
        entries.push(sitemapEntry(locale, {}, "v", slug));
      }
    }
    return entries;
  }

  if (kind.type === "events") {
    // Flags can flip after the manifest is cached: re-check current availability.
    if (!availability.events) {
      return [];
    }
    const eventSlugs = await fetchEventSitemapSlugs();
    const entries: SitemapUrlEntry[] = [];
    for (const locale of sitemapLocales()) {
      for (const slug of eventSlugs) {
        entries.push(sitemapEntry(locale, {}, "e", slug));
      }
    }
    return entries;
  }

  if (kind.type === "categories") {
    const categoryEntries = await fetchCategorySitemapEntries();
    const entries: SitemapUrlEntry[] = [];
    for (const locale of sitemapLocales()) {
      for (const category of categoryEntries) {
        if (category.path === "all") {
          continue;
        }
        entries.push(
          sitemapEntry(
            locale,
            category.lastModified ? { lastModified: category.lastModified } : {},
            "c",
            category.path,
          ),
        );
      }
    }
    return entries;
  }

  if (kind.type === "services") {
    // Flags can flip after the manifest is cached: re-check current availability.
    if (!availability.services) {
      return [];
    }
    const serviceSlugs = await fetchServiceSitemapSlugs();
    const entries: SitemapUrlEntry[] = [];
    for (const locale of sitemapLocales()) {
      for (const slug of serviceSlugs) {
        entries.push(sitemapEntry(locale, {}, "s", slug));
      }
    }
    return entries;
  }

  return null;
}

function formatLastMod(value: SitemapUrlEntry["lastModified"]): string | null {
  if (!value) {
    return null;
  }
  if (value instanceof Date) {
    return value.toISOString();
  }
  return String(value);
}

/** Serialize urlset XML for a chunk (same shape Next metadata routes emit). */
export function toUrlsetXml(entries: SitemapUrlEntry[]): string {
  const body = entries
    .map((entry) => {
      const lines = [`<loc>${escapeXml(entry.url)}</loc>`];
      const lastmod = formatLastMod(entry.lastModified);
      if (lastmod) {
        lines.push(`<lastmod>${escapeXml(lastmod)}</lastmod>`);
      }
      if (entry.changeFrequency) {
        lines.push(`<changefreq>${escapeXml(entry.changeFrequency)}</changefreq>`);
      }
      if (typeof entry.priority === "number") {
        lines.push(`<priority>${entry.priority}</priority>`);
      }
      return `<url>\n${lines.join("\n")}\n</url>`;
    })
    .join("\n");

  return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${body}\n</urlset>\n`;
}

/** Serialize a sitemap index listing chunk locs. */
export function toSitemapIndexXml(chunkUrls: string[]): string {
  const body = chunkUrls
    .map((url) => `<sitemap>\n<loc>${escapeXml(url)}</loc>\n</sitemap>`)
    .join("\n");
  return `<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${body}\n</sitemapindex>\n`;
}

export const SITEMAP_XML_HEADERS = {
  "Content-Type": "application/xml; charset=utf-8",
  "Cache-Control": "public, max-age=0, must-revalidate",
} as const;

/** True when a sitemap URL path is a public, indexable customer discovery URL. */
export function isCanonicalPublicSitemapUrl(url: string, siteUrl: string = getSiteUrl()): boolean {
  const base = siteUrl.replace(/\/$/, "");
  if (!url.startsWith(`${base}/`)) {
    return false;
  }
  let path: string;
  try {
    path = new URL(url).pathname;
  } catch {
    return false;
  }
  if (path.includes("?") || path.includes("#")) {
    return false;
  }
  const parts = path.split("/").filter(Boolean);
  const locale = parts[0];
  if (!locale || !sitemapLocales().includes(locale)) {
    return false;
  }
  const rest = parts.slice(1);
  if (rest.length === 0) {
    return true;
  }
  const head = rest[0];
  const tail = rest.slice(1);
  if (!head) {
    return false;
  }
  if (head === "p" || head === "v" || head === "e" || head === "s") {
    return tail.length === 1 && Boolean(tail[0]);
  }
  if (head === "c") {
    return tail.length >= 1 && tail.every(Boolean);
  }
  return (SITEMAP_STATIC_SEGMENTS as readonly string[]).includes(head) && tail.length === 0;
}
