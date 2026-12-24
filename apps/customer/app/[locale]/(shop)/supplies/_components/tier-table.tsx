import { formatK } from "@vergeo/i18n";

import { buildTierRows } from "../_lib/tier-rows";

import type { SupplyTier } from "../_lib/supplies-api";

export type TierTableLabels = {
  heading: string;
  quantity: string;
  unitPrice: string;
  fromQty: (count: number) => string;
  note: string;
};

type TierTableProps = {
  basePriceNgwee: number;
  moq: number;
  tiers: readonly SupplyTier[];
  labels: TierTableLabels;
};

/** Bulk price ladder for one supply. Display only: the cart derives the price. */
export function TierTable({ basePriceNgwee, moq, tiers, labels }: TierTableProps) {
  const rows = buildTierRows(basePriceNgwee, moq, tiers);
  return (
    <section
      aria-labelledby="supply-tiers-heading"
      data-testid="supply-tier-table"
      className="rounded border border-border bg-surface p-4"
    >
      <h2 id="supply-tiers-heading" className="font-display text-lg text-text">
        {labels.heading}
      </h2>
      <table className="mt-3 w-full text-sm">
        <thead>
          <tr className="text-left text-text-2">
            <th scope="col" className="py-1 font-medium">
              {labels.quantity}
            </th>
            <th scope="col" className="py-1 text-right font-medium">
              {labels.unitPrice}
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.fromQty} className="border-t border-border">
              <td className="py-2 text-text">{labels.fromQty(row.fromQty)}</td>
              <td className="py-2 text-right font-medium tabular-nums text-text">
                {formatK(row.priceNgwee)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-3 text-xs text-text-2">{labels.note}</p>
    </section>
  );
}
