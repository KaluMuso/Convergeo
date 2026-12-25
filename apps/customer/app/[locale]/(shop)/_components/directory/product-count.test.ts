import { describe, expect, it } from "vitest";

import { formatProductCount, productCountTemplates } from "./product-count";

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

describe("productCountTemplates", () => {
  it("turns a translated plural into two templates", () => {
    const t = productCountTemplates((count) => (count === 1 ? "1 icintu" : `${count} ifintu`));
    expect(t).toEqual({ one: "{count} icintu", other: "{count} ifintu" });
  });
});
