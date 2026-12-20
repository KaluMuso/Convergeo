import type { SupplyTier } from "./supplies-api";

export type TierRow = { fromQty: number; priceNgwee: number };

/**
 * Rows for the bulk-price table: the base price from the minimum order up to the
 * first tier, then each tier. A tier at or below the minimum order replaces the
 * base row. Display only — the cart derives the real price server-side.
 */
export function buildTierRows(
  basePriceNgwee: number,
  moq: number,
  tiers: readonly SupplyTier[],
): TierRow[] {
  const minimum = Math.max(1, moq);
  const sorted = [...tiers].sort((a, b) => a.min_qty - b.min_qty);
  const rows: TierRow[] = [];
  if ((sorted[0]?.min_qty ?? Infinity) > minimum) {
    rows.push({ fromQty: minimum, priceNgwee: basePriceNgwee });
  }
  for (const tier of sorted) {
    rows.push({ fromQty: Math.max(tier.min_qty, minimum), priceNgwee: tier.price_ngwee });
  }
  return rows;
}
