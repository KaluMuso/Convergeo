/** Client-side wholesale tier helpers (display + qty validation only). */

export type ApiPriceTier = {
  min_qty: number;
  price_ngwee: number;
};

export function parsePriceTiers(raw: unknown): ApiPriceTier[] {
  if (!Array.isArray(raw)) {
    return [];
  }
  const tiers: ApiPriceTier[] = [];
  for (const entry of raw) {
    if (!entry || typeof entry !== "object") {
      continue;
    }
    const min_qty = (entry as ApiPriceTier).min_qty;
    const price_ngwee = (entry as ApiPriceTier).price_ngwee;
    if (!Number.isInteger(min_qty) || !Number.isInteger(price_ngwee)) {
      continue;
    }
    if (min_qty < 1 || price_ngwee < 1) {
      continue;
    }
    tiers.push({ min_qty, price_ngwee });
  }
  return tiers.sort((a, b) => a.min_qty - b.min_qty);
}

/**
 * Mirrors `select_unit_price_ngwee` in services/api/app/services/cart/totals.py.
 * Presentation only — checkout authority stays on the server.
 */
export function selectWholesaleUnitPriceNgwee(
  basePriceNgwee: number,
  qty: number,
  tiers: readonly ApiPriceTier[],
  wholesaleEligible: boolean,
): number {
  if (!wholesaleEligible || tiers.length === 0) {
    return basePriceNgwee;
  }
  let best: ApiPriceTier | null = null;
  for (const tier of tiers) {
    if (qty >= tier.min_qty) {
      if (best === null || tier.min_qty > best.min_qty) {
        best = tier;
      }
    }
  }
  return best?.price_ngwee ?? basePriceNgwee;
}

export function effectiveCartLineMinimumQty(item: {
  wholesale?: boolean;
  moq?: number;
  min_steps?: number;
}): number {
  const minSteps = Math.max(1, item.min_steps ?? 1);
  if (!item.wholesale) {
    return minSteps;
  }
  return Math.max(minSteps, Math.max(1, item.moq ?? 1));
}
