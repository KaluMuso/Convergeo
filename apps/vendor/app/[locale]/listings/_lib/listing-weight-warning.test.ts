import { describe, expect, it } from "vitest";

import { CATEGORY_WEIGHT_GRAMS_RANGES } from "./category-weight-ranges";
import { listingWeightWarningKind, parseListingWeightGramsInput } from "./listing-weight-warning";

const PAPER = CATEGORY_WEIGHT_GRAMS_RANGES.find((row) => row.slug === "paper-notebooks")!;
const PHONES = CATEGORY_WEIGHT_GRAMS_RANGES.find((row) => row.slug === "mobile-phones")!;

describe("listingWeightWarningKind", () => {
  it("warns when weight is below the category minimum", () => {
    expect(listingWeightWarningKind(PAPER.categoryId, "100")).toBe("too_light");
  });

  it("warns when weight is above the category maximum", () => {
    expect(listingWeightWarningKind(PHONES.categoryId, "5000")).toBe("too_heavy");
  });

  it("is silent for a plausible weight", () => {
    expect(listingWeightWarningKind(PAPER.categoryId, "2500")).toBeNull();
  });

  it("is silent without a mapped category", () => {
    expect(listingWeightWarningKind("unknown-category", "100")).toBeNull();
  });

  it("is silent when weight is empty", () => {
    expect(listingWeightWarningKind(PAPER.categoryId, "")).toBeNull();
    expect(listingWeightWarningKind(PAPER.categoryId, "   ")).toBeNull();
  });
});

describe("parseListingWeightGramsInput", () => {
  it("rejects partial decimals", () => {
    expect(parseListingWeightGramsInput("12.5")).toBeNull();
  });
});
