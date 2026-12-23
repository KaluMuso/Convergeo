import { describe, expect, it } from "vitest";

import {
  buildAppliedFilterChips,
  decodePlpFilters,
  hasActivePlpFilters,
  plpEmptyBodyMessageKey,
} from "./plp-filters";

describe("buildAppliedFilterChips", () => {
  it("is empty for a blank filter state", () => {
    expect(
      buildAppliedFilterChips({
        condition: [],
        availability: [],
        installationAvailable: [],
        brand: [],
      }),
    ).toEqual([]);
    expect(
      hasActivePlpFilters({
        condition: [],
        availability: [],
        installationAvailable: [],
        brand: [],
      }),
    ).toBe(false);
  });

  it("emits chips for price, condition, availability, rating, and location", () => {
    const chips = buildAppliedFilterChips({
      minPrice: "10",
      maxPrice: "50",
      condition: ["new", "refurbished"],
      availability: ["in_stock"],
      minRating: "4",
      lat: "-15.4",
      lng: "28.3",
      radiusKm: "5",
      installationAvailable: ["yes"],
      brand: ["Samsung"],
    });

    expect(chips.map((chip) => chip.id)).toEqual([
      "price",
      "condition:new",
      "condition:refurbished",
      "availability:in_stock",
      "rating:4",
      "location",
      "installation:yes",
      "brand:Samsung",
    ]);
    expect(hasActivePlpFilters(decodePlpFilters(new URLSearchParams("condition=new")))).toBe(true);
  });
});

describe("plpEmptyBodyMessageKey", () => {
  it("branches cold-empty vs filtered-empty copy", () => {
    expect(plpEmptyBodyMessageKey({ condition: [], availability: [] })).toBe(
      "plp.emptyBodyNoFilters",
    );
    expect(
      plpEmptyBodyMessageKey(decodePlpFilters(new URLSearchParams("availability=in_stock"))),
    ).toBe("plp.emptyBodyFiltered");
  });
});
