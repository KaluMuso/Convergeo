"use client";

import { TierPriceLadder } from "@vergeo/ui/src/tier-price-ladder";

import { apiTiersToLadder, type ApiPriceTier } from "../../../../../lib/wholesale-tiers";

type TierMoqTableProps = {
  tiers: ApiPriceTier[] | null | undefined;
  moq: number;
  ladderHeading: string;
  rangeLabel: string;
  openRangeLabel: string;
  unitLabel: string;
  moqLabel: string;
  className?: string;
};

export function TierMoqTable({
  tiers,
  moq,
  ladderHeading,
  rangeLabel,
  openRangeLabel,
  unitLabel,
  moqLabel,
  className,
}: TierMoqTableProps) {
  const ladder = apiTiersToLadder(tiers);
  if (ladder.length === 0) {
    return null;
  }

  return (
    <div className={className} data-testid="tier-moq-table">
      <TierPriceLadder
        tiers={ladder}
        heading={ladderHeading}
        rangeLabel={rangeLabel}
        openRangeLabel={openRangeLabel}
        unitLabel={unitLabel}
      />
      {moq > 1 ? (
        <p className="mt-2 text-sm text-text-2" data-testid="wholesale-moq">
          {moqLabel}
        </p>
      ) : null}
    </div>
  );
}