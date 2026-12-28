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

describe("childCategoryRedirectPath with stray slashes", () => {
  it("never redirects a category to itself when its saved path starts with a slash", () => {
    const rows = [{ slug: "stg-catalogue", path: "/stg-catalogue" }];
    expect(childCategoryRedirectPath("en", ["stg-catalogue"], rows)).toBeNull();
  });

  it("ignores a trailing slash as well", () => {
    const rows = [{ slug: "stg-catalogue", path: "stg-catalogue/" }];
    expect(childCategoryRedirectPath("en", ["stg-catalogue"], rows)).toBeNull();
  });

  it("still sends a real child to a clean full path when the saved path has a leading slash", () => {
    const rows = [{ slug: "paper-notebooks", path: "/office-stationery/paper-notebooks" }];
    expect(childCategoryRedirectPath("en", ["paper-notebooks"], rows)).toBe(
      "/en/c/office-stationery/paper-notebooks",
    );
  });

  it("never returns the address it was asked for, whatever the saved path looks like", () => {
    const paths = ["/x", "x/", "//x", "/x/", "x", "a/x", "/a/x/", "///"];
    for (const path of paths) {
      const target = childCategoryRedirectPath("en", ["x"], [{ slug: "x", path }]);
      expect(target).not.toBe("/en/c/x");
      if (target) {
        expect(target).not.toContain("//");
      }
    }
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
