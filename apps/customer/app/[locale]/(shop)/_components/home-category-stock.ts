import { HOME_HERO_FALLBACK_SLIDES, type HomeHeroSlideDef } from "./home-hero-slides";

import type { CategoryRow } from "./merch-data";

type StockSignal = Pick<CategoryRow, "slug" | "has_listings">;

/**
 * Customer surfaces treat `has_listings === false` as empty (no live in-stock discoverable
 * listings in that category subtree). Unknown (`undefined`/`null`) keeps the row visible.
 */
export function categoryHasBrowsableListings(slug: string, categories: StockSignal[]): boolean {
  const row = categories.find((entry) => entry.slug === slug);
  if (!row) {
    return true;
  }
  return row.has_listings !== false;
}

export function filterHomeCategoryTiles(categories: CategoryRow[]): CategoryRow[] {
  return categories.filter((category) => !category.prohibited && category.has_listings !== false);
}

/** Curated carousel slides (not the brand primary) hide when their category is empty. */
export function filterCuratedHeroSlides(
  slides: readonly HomeHeroSlideDef[],
  categories: StockSignal[],
): HomeHeroSlideDef[] {
  return slides.filter((slide) => {
    if (slide.primary || slide.alwaysShown || !slide.categorySlug) {
      return true;
    }
    return categoryHasBrowsableListings(slide.categorySlug, categories);
  });
}

export function defaultCuratedHeroSlides(categories: StockSignal[]): HomeHeroSlideDef[] {
  return filterCuratedHeroSlides(HOME_HERO_FALLBACK_SLIDES, categories);
}
