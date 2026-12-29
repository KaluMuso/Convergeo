import { describe, expect, it } from "vitest";

import { CATEGORY_WEIGHT_GRAMS_RANGES } from "./category-weight-ranges";
import { listingWeightWarningKind, parseListingWeightGramsInput } from "./listing-weight-warning";

const PAPER = CATEGORY_WEIGHT_GRAMS_RANGES.find((row) => row.slug === "paper-notebooks")!;
const PHONES = CATEGORY_WEIGHT_GRAMS_RANGES.find((row) => row.slug === "mobile-phones")!;

/** Realistic catalog UUID — band matching uses slug, not id. */
const PAPER_CATEGORY_ID = "7c9e6679-7425-40de-944b-e07fc1f90ae7";

describe("listingWeightWarningKind", () => {
  it("warns when weight is below the category minimum", () => {
    expect(listingWeightWarningKind(PAPER.slug, "100")).toBe("too_light");
  });

  it("warns when weight is above the category maximum", () => {
    expect(listingWeightWarningKind(PHONES.slug, "5000")).toBe("too_heavy");
  });

  it("is silent for a plausible weight", () => {
    expect(listingWeightWarningKind(PAPER.slug, "2500")).toBeNull();
  });

  it("matches by category slug (not category id)", () => {
    expect(listingWeightWarningKind(PAPER.slug, "100")).toBe("too_light");
    expect(listingWeightWarningKind(PAPER_CATEGORY_ID, "100")).toBeNull();
  });

  it("is silent without a mapped category", () => {
    expect(listingWeightWarningKind("unknown-category", "100")).toBeNull();
  });

  it("is silent when weight is empty", () => {
    expect(listingWeightWarningKind(PAPER.slug, "")).toBeNull();
    expect(listingWeightWarningKind(PAPER.slug, "   ")).toBeNull();
  });
});

describe("parseListingWeightGramsInput", () => {
  it("rejects partial decimals", () => {
    expect(parseListingWeightGramsInput("12.5")).toBeNull();
  });
});
