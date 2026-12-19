"use client";

import { formatK } from "@vergeo/i18n";
import { useRef } from "react";

import {
  formatMadeToOrderLeadTime,
  formatListingQuantity,
  formatSaleIncrement,
  resolveSaleUnit,
  type LeadTimePhrases,
  type SaleUnitLabels,
} from "../sale-quantity";

import { effectiveCartLineMinimumQty } from "../../../../../lib/wholesale-pricing";
import { useWholesaleEligibility } from "../../../../../lib/use-wholesale-eligibility";
import { WholesaleTierLadder } from "../pdp/wholesale-tier-ladder";

import { QtyStepper, type QtyStepperLabels } from "./qty-stepper";
import { VariantLineLabel } from "./variant-line-label";

import type { CartLine, ChangeNotice } from "./mini-cart-drawer";

import { cartLineTitle } from "@/lib/cart-line-title";
import {
  focusAfterCartLineRemove,
  pickCartLineFocusTarget,
} from "@/lib/focus-after-cart-line-remove";

export type CartLineItemLabels = QtyStepperLabels & {
  /** Translated fallback when a line has no resolvable title (never the listing id). */
  untitledItem?: string;
  unitPrice: string;
  unitPriceMeasured: string;
  saleUnits: SaleUnitLabels;
  madeToOrderLeadTime: string;
  leadTimeWhen?: LeadTimePhrases;
  lineTotal: string;
  quotedPriceBadge: string;
  remove: string;
  removeLabel: string;
  saveForLater: string;
  saveForLaterLabel: string;
  outOfStockLine: string;
  /** "{group}: {value}" for the chosen colour/size. */
  variantOption?: string;
  variantSeparator?: string;
  /** W8: "Offer saving {amount}" under a line an offer priced. */
  offerSaving?: string;
  wholesaleMoq?: string;
};

type CartLineItemProps = {
  item: CartLine;
  locale: string;
  notice?: ChangeNotice;
  labels: CartLineItemLabels;
  /** Line cannot be purchased (stock, inactive, or conflict). */
  unavailable?: boolean;
  /** Checkout or URL asked us to draw attention to this line. */
  highlighted?: boolean;
  onQtyChange: (listingId: string, qty: number) => Promise<void>;
  onRemove: (listingId: string) => Promise<void>;
  onSaveForLater?: (listingId: string) => Promise<void>;
};

function isOutOfStock(notice?: ChangeNotice): boolean {
  return notice?.kind === "out_of_stock";
}

export function CartLineItem({
  item,
  locale,
  notice,
  labels,
  unavailable = false,
  highlighted = false,
  onQtyChange,
  onRemove,
  onSaveForLater,
}: CartLineItemProps) {
  const wholesaleEligible = useWholesaleEligibility();
  const lineRef = useRef<HTMLElement>(null);
  const title = cartLineTitle(item, labels.untitledItem);
  const outOfStock = unavailable || isOutOfStock(notice);
  const offerDiscount =
    typeof item.list_line_total_ngwee === "number"
      ? Math.max(0, item.list_line_total_ngwee - item.line_total_ngwee)
      : 0;
  const maxQty = notice?.kind === "qty_reduced" ? (notice.available_qty ?? item.qty) : 99;
  const saleUnit = resolveSaleUnit(item.sale_unit);
  const minimum = effectiveCartLineMinimumQty(item);
  const formatQuantity = (qty: number) =>
    formatListingQuantity(qty, saleUnit, item.unit_step_milli, locale, labels.saleUnits);
  const unitPriceLabel =
    saleUnit === "each"
      ? labels.unitPrice.replace("{amount}", formatK(item.unit_price_ngwee))
      : labels.unitPriceMeasured
          .replace("{amount}", formatK(item.unit_price_ngwee))
          .replace(
            "{quantity}",
            formatSaleIncrement(saleUnit, item.unit_step_milli, locale, labels.saleUnits),
          );
  const leadTimeLabel = formatMadeToOrderLeadTime(
    item.fulfilment_mode,
    item.lead_time_days,
    labels.madeToOrderLeadTime,
    labels.leadTimeWhen,
  );

  const handleRemove = async (): Promise<void> => {
    // Pick the focus target before the await: the line is detached once it is removed.
    const target = pickCartLineFocusTarget(lineRef.current);
    await onRemove(item.listing_id);
    requestAnimationFrame(() => focusAfterCartLineRemove(target));
  };

  return (
    <article
      ref={lineRef}
      data-testid={`cart-line-${item.listing_id}`}
      data-cart-highlighted={highlighted ? "true" : undefined}
      className={[
        "flex flex-col gap-3 rounded border bg-surface p-3",
        highlighted
          ? "border-warning ring-2 ring-warning/40"
          : unavailable
            ? "border-danger/50"
            : "border-border",
      ].join(" ")}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <h3
            className="truncate text-sm font-medium text-text outline-none focus-visible:shadow-focusRing"
            data-cart-line-focus
            tabIndex={-1}
          >
            {title}
          </h3>
          <VariantLineLabel
            options={item.variant_options}
            template={labels.variantOption ?? "{value}"}
            separator={labels.variantSeparator ?? ", "}
            testId={`cart-line-variant-${item.listing_id}`}
          />
          <p className="text-sm text-text-2">{unitPriceLabel}</p>
          {item.wholesale &&
          wholesaleEligible &&
          item.moq != null &&
          item.moq > 1 &&
          labels.wholesaleMoq ? (
            <p
              className="text-xs font-medium text-text-2"
              data-testid={`cart-line-moq-${item.listing_id}`}
            >
              {labels.wholesaleMoq.replace("{count}", String(item.moq))}
            </p>
          ) : null}
          {item.wholesale && item.price_tiers?.length ? (
            <WholesaleTierLadder
              basePriceNgwee={item.unit_price_ngwee}
              tiers={item.price_tiers}
              wholesaleEligible={wholesaleEligible}
              className="mt-1"
            />
          ) : null}
          {leadTimeLabel ? (
            <p
              className="text-xs font-medium text-text-2"
              data-testid={`cart-line-lead-time-${item.listing_id}`}
            >
              {leadTimeLabel}
            </p>
          ) : null}
          {item.is_rfq_quote ? (
            <p className="text-xs font-medium text-primary" data-testid="cart-line-rfq-badge">
              {labels.quotedPriceBadge}
            </p>
          ) : null}
          {outOfStock ? (
            <p className="text-sm font-medium text-danger" data-testid="cart-line-oos">
              {labels.outOfStockLine}
            </p>
          ) : null}
        </div>
        <div className="flex shrink-0 flex-col items-end">
          {offerDiscount > 0 ? (
            <s
              className="font-mono text-xs text-text-3"
              data-testid={`cart-line-list-${item.listing_id}`}
            >
              {formatK(item.list_line_total_ngwee ?? 0)}
            </s>
          ) : null}
          <p className="m-0 font-mono text-sm font-semibold text-text">
            {labels.lineTotal.replace("{amount}", formatK(item.line_total_ngwee))}
          </p>
          {offerDiscount > 0 && labels.offerSaving ? (
            <p
              className="m-0 text-xs font-medium text-success"
              data-testid={`cart-line-offer-saving-${item.listing_id}`}
            >
              {labels.offerSaving.replace("{amount}", formatK(offerDiscount))}
            </p>
          ) : null}
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <QtyStepper
          value={item.qty}
          min={minimum}
          max={outOfStock ? item.qty : maxQty}
          disabled={outOfStock}
          labels={labels}
          formatValue={formatQuantity}
          data-testid={`cart-qty-${item.listing_id}`}
          onChange={(qty) => onQtyChange(item.listing_id, qty)}
        />
        <div className="flex flex-wrap items-center gap-1">
          {onSaveForLater ? (
            <button
              type="button"
              className="min-h-11 min-w-11 px-2 text-sm text-text-2 underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
              aria-label={labels.saveForLaterLabel.replace("{title}", title)}
              data-testid={`cart-save-for-later-${item.listing_id}`}
              onClick={() => void onSaveForLater(item.listing_id)}
            >
              {labels.saveForLater}
            </button>
          ) : null}
          <button
            type="button"
            className="min-h-11 min-w-11 rounded border border-danger bg-danger/10 px-2 text-sm font-medium text-text focus-visible:outline-none focus-visible:shadow-focusRing"
            aria-label={labels.removeLabel.replace("{title}", title)}
            data-testid={`cart-remove-${item.listing_id}`}
            onClick={() => void handleRemove()}
          >
            {labels.remove}
          </button>
        </div>
      </div>
    </article>
  );
}
