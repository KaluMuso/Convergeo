import { describe, expect, it } from "vitest";

import { formatProductCount } from "./product-count";

const labels = { one: "{count} product", other: "{count} products" };

describe("formatProductCount", () => {
  it("uses the singular for exactly 1", () => {
    expect(formatProductCount(1, labels)).toBe("1 product");
  });
  it("uses the plural for 0 and for more than 1", () => {
    expect(formatProductCount(0, labels)).toBe("0 products");
    expect(formatProductCount(12, labels)).toBe("12 products");
  });
});
