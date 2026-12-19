import { describe, expect, it } from "vitest";

import {
  effectiveCartLineMinimumQty,
  parsePriceTiers,
  selectWholesaleUnitPriceNgwee,
} from "./wholesale-pricing";

describe("wholesale-pricing", () => {
  it("parses and sorts tier rows", () => {
    expect(
      parsePriceTiers([
        { min_qty: 10, price_ngwee: 4_000 },
        { min_qty: 5, price_ngwee: 4_500 },
      ]),
    ).toEqual([
      { min_qty: 5, price_ngwee: 4_500 },
      { min_qty: 10, price_ngwee: 4_000 },
    ]);
  });

  it("selects the best wholesale tier at qty boundaries", () => {
    const tiers = [
      { min_qty: 5, price_ngwee: 4_500 },
      { min_qty: 10, price_ngwee: 4_000 },
    ];
    expect(selectWholesaleUnitPriceNgwee(5_000, 4, tiers, true)).toBe(5_000);
    expect(selectWholesaleUnitPriceNgwee(5_000, 5, tiers, true)).toBe(4_500);
    expect(selectWholesaleUnitPriceNgwee(5_000, 10, tiers, true)).toBe(4_000);
    expect(selectWholesaleUnitPriceNgwee(5_000, 99, tiers, false)).toBe(5_000);
  });

  it("applies MOQ on wholesale cart lines only", () => {
    expect(effectiveCartLineMinimumQty({ wholesale: false, min_steps: 2, moq: 10 })).toBe(2);
    expect(effectiveCartLineMinimumQty({ wholesale: true, min_steps: 2, moq: 10 })).toBe(10);
  });
});
