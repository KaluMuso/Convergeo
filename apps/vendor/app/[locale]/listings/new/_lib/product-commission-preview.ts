import type { CommissionPreview, VendorCommissionOverrideActive } from "./types";

export type ProductCommissionPreviewResult = {
  commission: CommissionPreview;
  foundingLine: { ratePercent: number; endsAtIso: string } | null;
};

/**
 * Display-only merge: active vendor override wins on product listings; otherwise category rate.
 * Loading/error callers pass `override` as null and still use the category commission.
 */
export function resolveProductCommissionPreview(
  categoryCommission: CommissionPreview,
  override: VendorCommissionOverrideActive | null,
): ProductCommissionPreviewResult {
  if (override === null) {
    return { commission: categoryCommission, foundingLine: null };
  }

  return {
    commission: {
      category_key: categoryCommission.category_key,
      rate_bps: override.rate_bps,
      rate_percent: override.rate_percent,
    },
    foundingLine: {
      ratePercent: override.rate_percent,
      endsAtIso: override.ends_at,
    },
  };
}
