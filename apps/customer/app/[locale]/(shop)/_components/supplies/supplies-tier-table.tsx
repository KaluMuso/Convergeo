import { formatK } from "@vergeo/i18n";

import type { PriceTierRow } from "@vergeo/types";

export type SuppliesTierTableLabels = {
  heading: string;
  qtyHeader: string;
  unitHeader: string;
  each: string;
};

/**
 * Solid-surface tier ladder (not glass) for readable price comparison.
 * Caller must gate visibility to verified business buyers (D28).
 */
export function SuppliesTierTable({
  tiers,
  labels,
}: {
  tiers: ReadonlyArray<PriceTierRow>;
  labels: SuppliesTierTableLabels;
}) {
  const sorted = [...tiers]
    .filter(
      (row) =>
        Number.isInteger(row.min_qty) &&
        row.min_qty > 0 &&
        Number.isInteger(row.price_ngwee) &&
        row.price_ngwee > 0,
    )
    .sort((a, b) => a.min_qty - b.min_qty);
  if (sorted.length === 0) {
    return null;
  }

  return (
    <div className="space-y-2" data-testid="supplies-tier-table">
      <h3 className="m-0 text-sm font-semibold text-text">{labels.heading}</h3>
      <table className="w-full border-collapse overflow-hidden rounded-lg border border-border bg-surface text-sm">
        <thead>
          <tr className="border-b border-border bg-bg-2 text-left text-text-2">
            <th scope="col" className="px-3 py-2 font-semibold">
              {labels.qtyHeader}
            </th>
            <th scope="col" className="px-3 py-2 font-semibold">
              {labels.unitHeader}
            </th>
          </tr>
        </thead>
        <tbody>
          {sorted.map((row) => (
            <tr key={row.min_qty} className="border-b border-border last:border-0">
              <td className="px-3 py-2 text-text">{row.min_qty}+</td>
              <td className="v-price px-3 py-2 font-semibold text-text">
                {formatK(row.price_ngwee)}
                <span className="ml-1 text-xs font-normal text-text-2">{labels.each}</span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
