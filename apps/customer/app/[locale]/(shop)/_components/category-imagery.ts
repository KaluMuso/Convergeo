/**
 * Default category imagery for top-level departments.
 *
 * Merch payloads (`category_grid.images`) always win; these defaults keep the
 * home category rail photographic when no campaign art is configured. They
 * point at Pexels-sourced art on Cloudinary under `categories/2026-12/*`
 * (see `docs/ops/category-photos-2026-12.md`).
 */
export const DEFAULT_CATEGORY_IMAGES: Readonly<Record<string, string>> = {
  "groceries-staples": "categories/2026-12/rice-grains",
  "personal-care-beauty": "categories/2026-12/skincare",
  fashion: "categories/2026-12/chitenge-fabric",
  electronics: "categories/2026-12/mobile-phones",
  "home-living": "categories/2026-12/home-decor",
  // "office-stationery": "categories/2026-12/paper-notebooks",
  "light-hardware": "categories/2026-12/hand-tools",
};

export function defaultCategoryImage(slug: string): string | undefined {
  return Object.prototype.hasOwnProperty.call(DEFAULT_CATEGORY_IMAGES, slug)
    ? DEFAULT_CATEGORY_IMAGES[slug]
    : undefined;
}
