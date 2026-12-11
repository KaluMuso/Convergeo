import { describe, expect, it } from "vitest";

import { isBelowMoq, lineTotalNgwee, selectUnitPriceNgwee, type PriceTierRow } from "./price-tiers";

const TIERS: PriceTierRow[] = [
  { min_qty: 10, price_ngwee: 4_000 },
  { min_qty: 50, price_ngwee: 3_500 },
  { min_qty: 100, price_ngwee: 3_000 },
];

describe("selectUnitPriceNgwee", () => {
  const base = 5_000;

  it("returns retail base when not wholesale", () => {
    expect(
      selectUnitPriceNgwee({
        basePriceNgwee: base,
        wholesale: false,
        qty: 200,
        priceTiers: TIERS,
      }),
    ).toBe(base);
  });

  it("uses base below first tier boundary", () => {
    expect(
      selectUnitPriceNgwee({ basePriceNgwee: base, wholesale: true, qty: 9, priceTiers: TIERS }),
    ).toBe(base);
  });

  it("picks tier at exact min_qty boundaries", () => {
    expect(
      selectUnitPriceNgwee({ basePriceNgwee: base, wholesale: true, qty: 10, priceTiers: TIERS }),
    ).toBe(4_000);
    expect(
      selectUnitPriceNgwee({ basePriceNgwee: base, wholesale: true, qty: 50, priceTiers: TIERS }),
    ).toBe(3_500);
    expect(
      selectUnitPriceNgwee({ basePriceNgwee: base, wholesale: true, qty: 99, priceTiers: TIERS }),
    ).toBe(3_500);
    expect(
      selectUnitPriceNgwee({
        basePriceNgwee: base,
        wholesale: true,
        qty: 100,
        priceTiers: TIERS,
      }),
    ).toBe(3_000);
  });

  it("handles huge quantities without float drift", () => {
    const unit = selectUnitPriceNgwee({
      basePriceNgwee: base,
      wholesale: true,
      qty: 1_000_000,
      priceTiers: TIERS,
    });
    expect(unit).toBe(3_000);
    expect(lineTotalNgwee(1_000_000, unit)).toBe(3_000_000_000);
  });

  it("ignores malformed tier rows", () => {
    expect(
      selectUnitPriceNgwee({
        basePriceNgwee: base,
        wholesale: true,
        qty: 50,
        priceTiers: [
          { min_qty: 10.5, price_ngwee: 1 },
          { min_qty: 50, price_ngwee: 3_500 },
        ],
      }),
    ).toBe(3_500);
  });
});

describe("lineTotalNgwee", () => {
  it("multiplies integers exactly", () => {
    expect(lineTotalNgwee(120, 8_500)).toBe(1_020_000);
  });
});

describe("isBelowMoq", () => {
  it("flags wholesale below MOQ only", () => {
    expect(isBelowMoq(true, 10, 9)).toBe(true);
    expect(isBelowMoq(true, 10, 10)).toBe(false);
    expect(isBelowMoq(false, 10, 1)).toBe(false);
  });
});
