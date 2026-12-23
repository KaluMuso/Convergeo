import { describe, expect, it } from "vitest";

import { isValidCollectionSlug, slugifyBundleName } from "./collections-client";

describe("collections client helpers", () => {
  it("slugifies bundle names for storefront links", () => {
    expect(slugifyBundleName("  Grade 7 Starter Pack  ")).toBe("grade-7-starter-pack");
  });

  it("rejects invalid slugs", () => {
    expect(isValidCollectionSlug("ab")).toBe(true);
    expect(isValidCollectionSlug("a")).toBe(false);
    expect(isValidCollectionSlug("UPPER")).toBe(false);
    expect(isValidCollectionSlug("bad_slug")).toBe(false);
  });
});
