import type { PriceTier } from "@vergeo/ui/src/tier-price-ladder";

export type ApiPriceTier = {
  min_qty: number;
  price_ngwee: number;
};

export function apiTiersToLadder(tiers: ApiPriceTier[] | null | undefined): PriceTier[] {
  if (!tiers?.length) {
    return [];
  }
  return tiers
    .filter(
      (tier) =>
        Number.isInteger(tier.min_qty) &&
        tier.min_qty > 0 &&
        Number.isInteger(tier.price_ngwee) &&
        tier.price_ngwee > 0,
    )
    .sort((a, b) => a.min_qty - b.min_qty)
    .map((tier, index, sorted) => {
      const next = sorted[index + 1];
      return {
        minQty: tier.min_qty,
        maxQty: next ? next.min_qty - 1 : null,
        unitNgwee: tier.price_ngwee,
      };
    });
}

export function lowestTierUnitNgwee(tiers: ApiPriceTier[] | null | undefined): number | null {
  const ladder = apiTiersToLadder(tiers);
  if (ladder.length === 0) {
    return null;
  }
  return ladder.reduce(
    (best, tier) => (tier.unitNgwee < best ? tier.unitNgwee : best),
    ladder[0]!.unitNgwee,
  );
}