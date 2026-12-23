import { describe, expect, it } from "vitest";

import { childCategoryRedirectPath } from "./category-redirect";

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
