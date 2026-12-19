import { describe, expect, it } from "vitest";

import { apiTiersToLadder, lowestTierUnitNgwee } from "./wholesale-tiers";

describe("apiTiersToLadder", () => {
  it("maps API tiers to ladder steps with open-ended top band", () => {
    const ladder = apiTiersToLadder([
      { min_qty: 1, price_ngwee: 5_000 },
      { min_qty: 10, price_ngwee: 4_200 },
    ]);
    expect(ladder).toEqual([
      { minQty: 1, maxQty: 9, unitNgwee: 5_000 },
      { minQty: 10, maxQty: null, unitNgwee: 4_200 },
    ]);
  });

  it("returns lowest tier unit for card pricing", () => {
    expect(
      lowestTierUnitNgwee([
        { min_qty: 5, price_ngwee: 4_000 },
        { min_qty: 20, price_ngwee: 3_500 },
      ]),
    ).toBe(3_500);
  });
});