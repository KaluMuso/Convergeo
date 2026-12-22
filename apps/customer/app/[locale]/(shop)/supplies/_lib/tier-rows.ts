import type { SupplyTier } from "./supplies-api";

export type TierRow = { fromQty: number; priceNgwee: number };

/**
 * Rows for the bulk-price table: the base price from the minimum order up to the
 * first tier, then each tier. Tiers at or below the minimum order collapse into
 * the single row for the minimum quantity. Display only — the cart derives the real price server-side.
 */
export function buildTierRows(
  basePriceNgwee: number,
  moq: number,
  tiers: readonly SupplyTier[],
): TierRow[] {
  const minimum = Math.max(1, moq);
  const sorted = [...tiers].sort((a, b) => a.min_qty - b.min_qty);
  const covered = sorted.filter((t) => t.min_qty <= minimum);
  const later = sorted.filter((t) => t.min_qty > minimum);
  // The tier with the greatest threshold at or below the minimum order is the one
  // the server charges at that quantity (select_unit_price_ngwee), so show only it.
  const atMinimum = covered[covered.length - 1];
  const rows: TierRow[] = [
    { fromQty: minimum, priceNgwee: atMinimum ? atMinimum.price_ngwee : basePriceNgwee },
  ];
  for (const tier of later) {
    rows.push({ fromQty: tier.min_qty, priceNgwee: tier.price_ngwee });
  }
  return rows;
}
