"use client";

import { TierPriceLadder, type PriceTier } from "@vergeo/ui/src/tier-price-ladder";
import { useTranslations } from "next-intl";

import { parsePriceTiers, type ApiPriceTier } from "../../../../../lib/wholesale-pricing";

export type WholesaleTierLadderProps = {
  basePriceNgwee: number;
  tiers: readonly ApiPriceTier[] | unknown;
  wholesaleEligible: boolean;
  className?: string;
};

function toLadderTiers(basePriceNgwee: number, tiers: readonly ApiPriceTier[]): PriceTier[] {
  const sorted = [...tiers].sort((a, b) => a.min_qty - b.min_qty);
  const withBase: ApiPriceTier[] =
    sorted.length === 0 || sorted[0]!.min_qty > 1
      ? [{ min_qty: 1, price_ngwee: basePriceNgwee }, ...sorted]
      : sorted;
  return withBase.map((tier, index) => {
    const next = withBase[index + 1];
    return {
      minQty: tier.min_qty,
      maxQty: next ? next.min_qty - 1 : null,
      unitNgwee: tier.price_ngwee,
    };
  });
}

/**
 * Renders bulk tier ladder for verified business buyers only (D28).
 */
export function WholesaleTierLadder({
  basePriceNgwee,
  tiers,
  wholesaleEligible,
  className,
}: WholesaleTierLadderProps) {
  const t = useTranslations("catalog");
  if (!wholesaleEligible) {
    return null;
  }
  const parsed = parsePriceTiers(tiers);
  if (parsed.length === 0) {
    return null;
  }
  return (
    <TierPriceLadder
      className={className}
      heading={t("pdp.buyBox.wholesaleTiersHeading")}
      unitLabel={t("pdp.buyBox.wholesaleTiersEach")}
      rangeLabel={t.raw("pdp.buyBox.wholesaleTierRange") as string}
      openRangeLabel={t.raw("pdp.buyBox.wholesaleTierRangeOpen") as string}
      tiers={toLadderTiers(basePriceNgwee, parsed)}
    />
  );
}
