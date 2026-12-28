import { describe, expect, it } from "vitest";

import { DEFAULT_CATEGORY_IMAGES, defaultCategoryImage } from "./category-imagery";

describe("default category imagery", () => {
  it("uses December 2026 Pexels art for stocked departments", () => {
    expect(defaultCategoryImage("fashion")).toBe("categories/2026-12/chitenge-fabric");
    expect(defaultCategoryImage("electronics")).toBe("categories/2026-12/mobile-phones");
  });

  it("falls back to line icons for office-stationery until paper-notebooks art lands", () => {
    expect(DEFAULT_CATEGORY_IMAGES).not.toHaveProperty("office-stationery");
    expect(defaultCategoryImage("office-stationery")).toBeUndefined();
  });
});
