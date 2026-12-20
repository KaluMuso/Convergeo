import { describe, expect, it } from "vitest";

import { buildTierRows } from "./tier-rows";

describe("buildTierRows", () => {
  it("starts at the minimum order with the base price, then each tier", () => {
    expect(
      buildTierRows(50_000, 10, [
        { min_qty: 50, price_ngwee: 40_000 },
        { min_qty: 20, price_ngwee: 45_000 },
      ]),
    ).toEqual([
      { fromQty: 10, priceNgwee: 50_000 },
      { fromQty: 20, priceNgwee: 45_000 },
      { fromQty: 50, priceNgwee: 40_000 },
    ]);
  });

  it("drops the base row when a tier already applies at the minimum order", () => {
    expect(buildTierRows(50_000, 10, [{ min_qty: 5, price_ngwee: 45_000 }])).toEqual([
      { fromQty: 10, priceNgwee: 45_000 },
    ]);
  });

  it("shows only the base row when there are no tiers", () => {
    expect(buildTierRows(50_000, 0, [])).toEqual([{ fromQty: 1, priceNgwee: 50_000 }]);
  });

  it("keeps only the highest tier at or below the minimum order", () => {
    expect(
      buildTierRows(50_000, 10, [
        { min_qty: 1, price_ngwee: 48_000 },
        { min_qty: 5, price_ngwee: 45_000 },
        { min_qty: 20, price_ngwee: 40_000 },
      ]),
    ).toEqual([
      { fromQty: 10, priceNgwee: 45_000 },
      { fromQty: 20, priceNgwee: 40_000 },
    ]);
  });
});
