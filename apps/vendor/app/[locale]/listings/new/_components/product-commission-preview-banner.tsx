"use client";

import { formatLusakaDateTimeFromIso } from "@vergeo/i18n";
import { useMemo } from "react";

import { resolveProductCommissionPreview } from "../_lib/product-commission-preview";

import { CommissionBanner } from "./commission-banner";

import type { CommissionPreview } from "../_lib/types";
import type { VendorCommissionOverrideSnapshot } from "../_lib/use-vendor-commission-override";

type ProductCommissionPreviewBannerProps = {
  locale: string;
  categoryCommission: CommissionPreview;
  categoryName?: string;
  overrideSnapshot: VendorCommissionOverrideSnapshot;
  labels: {
    heading: string;
    body: string;
    rate: string;
    foundingLine: string;
    nonProductsNote: string;
  };
};

export function ProductCommissionPreviewBanner({
  locale,
  categoryCommission,
  categoryName,
  overrideSnapshot,
  labels,
}: ProductCommissionPreviewBannerProps) {
  const useCategoryOnly = overrideSnapshot.loadState !== "ready";

  const preview = useMemo(
    () =>
      resolveProductCommissionPreview(
        categoryCommission,
        useCategoryOnly ? null : overrideSnapshot.active,
      ),
    [categoryCommission, overrideSnapshot.active, useCategoryOnly],
  );

  const foundingText = useMemo(() => {
    if (!preview.foundingLine) {
      return null;
    }
    const date = formatLusakaDateTimeFromIso(preview.foundingLine.endsAtIso, locale);
    if (!date) {
      return null;
    }
    return labels.foundingLine
      .replace("{rate}", String(preview.foundingLine.ratePercent))
      .replace("{date}", date);
  }, [labels.foundingLine, locale, preview.foundingLine]);

  return (
    <CommissionBanner
      commission={preview.commission}
      categoryName={categoryName}
      foundingLine={foundingText}
      nonProductsNote={labels.nonProductsNote}
      labels={{
        heading: labels.heading,
        body: labels.body,
        rate: labels.rate,
      }}
      loading={overrideSnapshot.loadState !== "ready"}
    />
  );
}
