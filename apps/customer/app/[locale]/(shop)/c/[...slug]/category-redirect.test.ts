import { describe, expect, it } from "vitest";

import { childCategoryRedirectPath, isUnknownCategoryPath } from "./category-redirect";

const ROWS = [
  { slug: "office-stationery", path: "office-stationery" },
  { slug: "paper-notebooks", path: "office-stationery/paper-notebooks" },
];

describe("childCategoryRedirectPath", () => {
  it("sends a bare subcategory slug to its full path", () => {
    expect(childCategoryRedirectPath("en", ["paper-notebooks"], ROWS)).toBe(
      "/en/c/office-stationery/paper-notebooks",
    );
  });

  it("keeps the query string, including repeated keys", () => {
    expect(
      childCategoryRedirectPath("fr", ["paper-notebooks"], ROWS, {
        sort: "price_asc",
        brand: ["a", "b"],
        empty: undefined,
      }),
    ).toBe("/fr/c/office-stationery/paper-notebooks?sort=price_asc&brand=a&brand=b");
  });

  it("leaves top-level categories, the full path, all and unknown slugs alone", () => {
    expect(childCategoryRedirectPath("en", ["office-stationery"], ROWS)).toBeNull();
    expect(
      childCategoryRedirectPath("en", ["office-stationery", "paper-notebooks"], ROWS),
    ).toBeNull();
    expect(childCategoryRedirectPath("en", ["all"], ROWS)).toBeNull();
    expect(childCategoryRedirectPath("en", ["nope"], ROWS)).toBeNull();
    expect(childCategoryRedirectPath("en", [], ROWS)).toBeNull();
  });
});

describe("isUnknownCategoryPath", () => {
  it("flags an address that is not a category", () => {
    expect(isUnknownCategoryPath(["nope-nothing"], ROWS)).toBe(true);
    expect(isUnknownCategoryPath(["office-stationery", "nope"], ROWS)).toBe(true);
  });

  it("accepts real categories, nested paths and the all page", () => {
    expect(isUnknownCategoryPath(["office-stationery"], ROWS)).toBe(false);
    expect(isUnknownCategoryPath(["office-stationery", "paper-notebooks"], ROWS)).toBe(false);
    expect(isUnknownCategoryPath(["all"], ROWS)).toBe(false);
  });

  it("does not guess when the category list is empty", () => {
    expect(isUnknownCategoryPath(["anything"], [])).toBe(false);
  });
});
