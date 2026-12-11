/**
 * Wholesale tier selection — mirrors ``select_unit_price_ngwee`` in
 * ``services/api/app/services/cart/totals.py``. Keep in sync; integer ngwee only.
 */
export type PriceTierRow = {
  min_qty: number;
  price_ngwee: number;
};

export function selectUnitPriceNgwee(params: {
  basePriceNgwee: number;
  wholesale: boolean;
  qty: number;
  priceTiers: ReadonlyArray<PriceTierRow> | null | undefined;
}): number {
  const { basePriceNgwee, wholesale, qty, priceTiers } = params;
  if (wholesale && priceTiers && priceTiers.length > 0) {
    const applicable = priceTiers.filter(
      (tier) =>
        Number.isInteger(tier.min_qty) && Number.isInteger(tier.price_ngwee) && qty >= tier.min_qty,
    );
    if (applicable.length > 0) {
      const best = applicable.reduce((prev, tier) => (tier.min_qty >= prev.min_qty ? tier : prev));
      return best.price_ngwee;
    }
  }
  return basePriceNgwee;
}

export function lineTotalNgwee(qty: number, unitPriceNgwee: number): number {
  return qty * unitPriceNgwee;
}

/** True when a wholesale line is below the vendor MOQ (display-only; cart enforces separately). */
export function isBelowMoq(wholesale: boolean, moq: number, qty: number): boolean {
  return wholesale && qty < moq;
}
