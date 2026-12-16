"use client";

import { glassClass } from "@vergeo/ui/src/glass";

import type { CommissionPreview } from "../_lib/types";

type CommissionBannerProps = {
  commission: CommissionPreview;
  categoryName?: string;
  foundingLine?: string | null;
  nonProductsNote?: string;
  loading?: boolean;
  labels: {
    heading: string;
    body: string;
    rate: string;
  };
};

export function CommissionBanner({
  commission,
  categoryName,
  foundingLine,
  nonProductsNote,
  loading = false,
  labels,
}: CommissionBannerProps) {
  const rateLabel = labels.rate.replace("{rate}", String(commission.rate_percent));

  return (
    <aside
      data-testid="product-commission-preview"
      className={`rounded-lg border border-border p-3 ${glassClass("card")}`}
      aria-busy={loading || undefined}
      aria-label={labels.heading}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="space-y-1">
          <p className="text-sm font-medium text-text">{labels.heading}</p>
          <p className="text-sm text-text-2">{labels.body}</p>
          {foundingLine ? (
            <p className="text-sm font-medium text-text" data-testid="commission-founding-line">
              {foundingLine}
            </p>
          ) : null}
          {nonProductsNote ? <p className="text-xs text-text-3">{nonProductsNote}</p> : null}
          {categoryName ? <p className="text-xs text-text-3">{categoryName}</p> : null}
        </div>
        <span className="shrink-0 rounded-md border border-border bg-surface px-2 py-1 text-sm font-semibold tabular-nums text-text shadow-sm">
          {rateLabel}
        </span>
      </div>
    </aside>
  );
}
