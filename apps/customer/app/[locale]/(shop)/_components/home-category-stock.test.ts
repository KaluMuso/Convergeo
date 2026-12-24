import { describe, expect, it } from "vitest";

import {
  categoryHasBrowsableListings,
  filterCuratedHeroSlides,
  filterHomeCategoryTiles,
} from "./home-category-stock";
import { HOME_HERO_FALLBACK_SLIDES } from "./home-hero-slides";

describe("home category stock gating", () => {
  const signals = [
    { slug: "chitenge-fabric", has_listings: true },
    { slug: "laptops-computers", has_listings: false },
    { slug: "solar-power", has_listings: undefined },
  ];

  it("keeps unknown and stocked categories visible", () => {
    expect(categoryHasBrowsableListings("chitenge-fabric", signals)).toBe(true);
    expect(categoryHasBrowsableListings("solar-power", signals)).toBe(true);
    expect(categoryHasBrowsableListings("missing-slug", signals)).toBe(true);
    expect(categoryHasBrowsableListings("laptops-computers", signals)).toBe(false);
  });

  it("drops empty curated hero slides but keeps the brand slide", () => {
    const filtered = filterCuratedHeroSlides(HOME_HERO_FALLBACK_SLIDES, signals);
    expect(filtered.map((slide) => slide.key)).toEqual([
      "marketplace",
      "fashion",
      "power",
      "essentials",
      "office",
      "protection",
      "sell",
    ]);
    expect(filtered.length).toBeGreaterThanOrEqual(3);
  });

  it("keeps exactly the three always-true slides when every category is empty", () => {
    const allEmpty = HOME_HERO_FALLBACK_SLIDES.flatMap((slide) =>
      slide.categorySlug ? [{ slug: slide.categorySlug, has_listings: false }] : [],
    );
    const filtered = filterCuratedHeroSlides(HOME_HERO_FALLBACK_SLIDES, allEmpty);
    expect(filtered.map((slide) => slide.key)).toEqual(["marketplace", "protection", "sell"]);
  });

  it("filters home category tiles by has_listings", () => {
    const tiles = filterHomeCategoryTiles([
      {
        id: "1",
        name: "Fashion",
        slug: "fashion",
        path: "fashion",
        position: 0,
        parent_id: null,
        prohibited: false,
        has_listings: true,
      },
      {
        id: "2",
        name: "Tech",
        slug: "electronics",
        path: "electronics",
        position: 1,
        parent_id: null,
        prohibited: false,
        has_listings: false,
      },
    ]);
    expect(tiles.map((row) => row.slug)).toEqual(["fashion"]);
  });
});
