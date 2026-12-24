"use client";

import { formatK } from "@vergeo/i18n";
import { Badge } from "@vergeo/ui/src/badge";
import { Button } from "@vergeo/ui/src/button";
import { CornerRibbon } from "@vergeo/ui/src/corner-ribbon";
import { PriceBlock } from "@vergeo/ui/src/price-block";
import { emitToastKey } from "@vergeo/ui/src/toast";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useMemo, useRef, useState, type ReactNode, type Ref } from "react";

import { formatKWhole } from "../../../../../lib/format-k-whole";
import { usePilotHideConfig } from "../../../../../lib/pilot-hide-context";
import {
  catalogSaleUnitLabels,
  formatListingQuantity,
  formatSaleIncrement,
  resolveMinimumSteps,
  resolveSaleUnit,
  type SaleUnit,
  type SaleUnitLabels,
  translateMadeToOrder,
} from "../sale-quantity";
import { SoldByVendorLabel } from "../seller-name-link";

import { ConditionBadge, type ListingCondition } from "./condition-badge";
import { PickupLocationPicker, type PickupLocationPickerLabels } from "./pickup-location-picker";
import { useHasSimilarItems } from "./use-has-similar-items";
import { usePickupLocationSelection } from "./use-pickup-location-selection";

import type { ListingPurchaseControls } from "./use-listing-purchase";

// Only out-of-stock listings need it; keep it off the in-stock first load.
const NotifyBackInStock = dynamic(
  () => import("./notify-back-in-stock").then((mod) => mod.NotifyBackInStock),
  { ssr: false, loading: () => null },
);

export type BuyBoxListing = {
  id: string;
  title: string;
  priceNgwee: number;
  /** Quantity tiers (wholesale supplies). Display only: the server re-derives the charged price. */
  priceTiers?: ReadonlyArray<{ minQty: number; priceNgwee: number }>;
  condition: ListingCondition;
  productClass?: string;
  stockMode: "tracked" | "always_available";
  stockQty: number | null;
  /** platform_config low_stock_threshold from the public config API; null/undefined = no low-stock label. */
  lowStockThreshold?: number | null;
  moq: number;
  inStock: boolean;
  saleUnit?: SaleUnit;
  unitStepMilli?: number;
  minSteps?: number;
  leadTimeDays?: number | null;
  vendorCapacityPerWeek?: number | null;
};

export type BuyBoxSellerSummary = {
  displayName: string;
  vendorSlug?: string | null;
  ratingLabel: string | null;
  preferred: boolean;
};

export type BuyBoxLabels = {
  priceLabel: string;
  quantityLabel: string;
  buyBoxAriaLabel: string;
  decreaseLabel: string;
  increaseLabel: string;
  decreaseSymbol: string;
  increaseSymbol: string;
  addToCartLabel: string;
  /** Shown while the add-to-cart request is in flight. */
  addingToCartLabel: string;
  /** Shown when add-to-cart fails (network / API) — never “coming soon”. */
  addToCartErrorLabel: string;
  inStockLabel: string;
  outOfStockLabel: string;
  alwaysAvailableLabel: string;
  singleVendorLabel: string;
  conditionNewLabel: string;
  conditionRefurbishedLabel: string;
  conditionUsedLabel: string;
  conditionAuthenticityLabel: string;
};

export type BuyBoxProps = {
  listing: BuyBoxListing;
  labels: BuyBoxLabels;
  pickupLabels: PickupLocationPickerLabels;
  singleVendor: boolean;
  onAddedToCart?: () => void;
  /** Shared qty/ATC when sticky mobile bar is wired from the parent. */
  purchase?: ListingPurchaseControls;
  buyBoxRef?: Ref<HTMLElement | null>;
  seller?: BuyBoxSellerSummary | null;
  /** Required when `seller.preferred` is true. */
  preferredBadgeLabel?: string;
  /** Honest multi-seller price framing (lowest / delta). */
  priceContextLabel?: string | null;
  compareHref?: string | null;
  compareLabel?: string;
  deliveryFeeNgwee?: number | null;
  /** Real cash limit (ngwee). Leave unset/null to hide the cash line. */
  codCapNgwee?: number | null;
  /** Cash-on-delivery line. Off unless cash can be chosen (see lib/cash-choosable.ts). */
  showCashOnDelivery?: boolean;
  wishlistSlot?: ReactNode;
  /** Colour/size picker, rendered above pickup + quantity. */
  variantSlot?: ReactNode;
  /** Struck-through "was" price for the chosen variant, in ngwee. */
  compareAtNgwee?: number | null;
  locale?: string;
};

/** Unit price at a quantity: the tier with the greatest threshold <= qty, else the base price. */
export function unitPriceAtQuantity(listing: BuyBoxListing, qty: number): number {
  let price = listing.priceNgwee;
  let best = -1;
  for (const tier of listing.priceTiers ?? []) {
    if (tier.minQty <= qty && tier.minQty > best) {
      best = tier.minQty;
      price = tier.priceNgwee;
    }
  }
  return price;
}

export function getMinimumQuantity(listing: BuyBoxListing): number {
  return Math.max(1, listing.moq, resolveMinimumSteps(listing.minSteps));
}

export function getMaxQuantity(listing: BuyBoxListing): number | null {
  const minimum = getMinimumQuantity(listing);
  // Retail soft cap, lifted so a wholesale minimum order and its tiers stay reachable.
  const softCap = Math.max(99, minimum, ...(listing.priceTiers ?? []).map((tier) => tier.minQty));
  if (!listing.inStock) {
    return minimum;
  }
  if (listing.productClass === "E" || listing.leadTimeDays != null) {
    const capacity = listing.vendorCapacityPerWeek;
    if (typeof capacity === "number" && capacity > 0) {
      return Math.max(minimum, capacity);
    }
    return softCap;
  }
  if (listing.stockMode === "always_available") {
    return softCap;
  }
  if (listing.stockQty === null) {
    return softCap;
  }
  return Math.max(minimum, listing.stockQty);
}

export function clampQuantity(value: number, listing: BuyBoxListing): number {
  const min = getMinimumQuantity(listing);
  const max = getMaxQuantity(listing);
  if (max === null) {
    return Math.max(min, value);
  }
  return Math.min(Math.max(min, value), max);
}

export function getStockLabel(
  listing: BuyBoxListing,
  labels: Pick<BuyBoxLabels, "inStockLabel" | "outOfStockLabel" | "alwaysAvailableLabel"> & {
    lowStockLabel: (count: number) => string;
  },
): string {
  if (!listing.inStock) {
    return labels.outOfStockLabel;
  }
  if (listing.productClass === "E" || (listing.leadTimeDays != null && listing.leadTimeDays > 0)) {
    return labels.alwaysAvailableLabel;
  }
  if (listing.stockMode === "always_available") {
    return labels.alwaysAvailableLabel;
  }
  if (
    listing.stockQty !== null &&
    typeof listing.lowStockThreshold === "number" &&
    listing.stockQty <= listing.lowStockThreshold
  ) {
    return labels.lowStockLabel(listing.stockQty);
  }
  return labels.inStockLabel;
}

export function BuyBox({
  listing,
  labels,
  pickupLabels,
  singleVendor,
  onAddedToCart,
  purchase,
  buyBoxRef,
  seller,
  preferredBadgeLabel,
  priceContextLabel,
  compareHref,
  compareLabel,
  wishlistSlot,
  variantSlot,
  compareAtNgwee,
  deliveryFeeNgwee,
  codCapNgwee = null,
  showCashOnDelivery = false,
  locale = "en",
}: BuyBoxProps) {
  const t = useTranslations("catalog");
  const { askVergeo } = usePilotHideConfig();
  const [quantity, setQuantity] = useState(() =>
    clampQuantity(getMinimumQuantity(listing), listing),
  );
  const [adding, setAdding] = useState(false);
  const addingRef = useRef(false);
  const [addedMessage, setAddedMessage] = useState<string | null>(null);
  const [addError, setAddError] = useState<string | null>(null);
  // Only used when `purchase` is not supplied (standalone-listing path) —
  // when it is, the caller's useListingPurchase() already owns this state.
  const internalPickup = usePickupLocationSelection(purchase ? null : listing.id);

  const maxQuantity = useMemo(() => getMaxQuantity(listing), [listing]);
  const unitLabels: SaleUnitLabels = useMemo(() => catalogSaleUnitLabels(t), [t]);
  const saleUnit = resolveSaleUnit(listing.saleUnit);
  const formattedQuantity = formatListingQuantity(
    purchase?.quantity ?? quantity,
    saleUnit,
    listing.unitStepMilli,
    locale,
    unitLabels,
  );
  const formattedMinimum = formatListingQuantity(
    getMinimumQuantity(listing),
    saleUnit,
    listing.unitStepMilli,
    locale,
    unitLabels,
  );
  const formattedIncrement = formatSaleIncrement(
    saleUnit,
    listing.unitStepMilli,
    locale,
    unitLabels,
  );
  const localStockLabel = useMemo(
    () =>
      getStockLabel(listing, {
        ...labels,
        lowStockLabel: (count) =>
          saleUnit === "each"
            ? t("pdp.buyBox.lowStock", { count })
            : t("pdp.buyBox.lowStockQuantity", {
                quantity: formatListingQuantity(
                  count,
                  saleUnit,
                  listing.unitStepMilli,
                  locale,
                  unitLabels,
                ),
              }),
      }),
    [listing, labels, locale, saleUnit, t, unitLabels],
  );
  const conditionLabel =
    listing.condition === "new"
      ? labels.conditionNewLabel
      : listing.condition === "used"
        ? labels.conditionUsedLabel
        : labels.conditionRefurbishedLabel;
  const showAuthenticityBadge = listing.productClass === "D" || listing.condition === "used";
  const leadTimeDays =
    listing.leadTimeDays != null && listing.leadTimeDays > 0 ? listing.leadTimeDays : null;

  const decrease = useCallback(() => {
    setQuantity((current) => clampQuantity(current - 1, listing));
  }, [listing]);

  const increase = useCallback(() => {
    setQuantity((current) => clampQuantity(current + 1, listing));
  }, [listing]);

  const handleAddToCart = useCallback(async () => {
    if (!listing.inStock || adding || addingRef.current) {
      return;
    }
    // Same fail-closed gate as useListingPurchase's handleAddToCart — never
    // send add-to-cart while branch-tracking status is unknown or a
    // required branch hasn't been chosen yet.
    if (internalPickup.branchTracked !== false && !internalPickup.selectedLocationId) {
      setAddError(t("pdp.buyBox.pickup.required"));
      return;
    }

    addingRef.current = true;
    setAdding(true);
    setAddError(null);
    setAddedMessage(null);

    try {
      const { addCartItem, openMiniCart, setLastAddedMessage } =
        await import("../cart/mini-cart-drawer");
      await addCartItem(
        listing.id,
        quantity,
        undefined,
        internalPickup.selectedLocationId
          ? {
              pickupLocationId: internalPickup.selectedLocationId,
              fulfilment: "pickup",
            }
          : undefined,
      );
      setAddedMessage(labels.addToCartLabel);
      setLastAddedMessage(labels.addToCartLabel);
      openMiniCart();
      emitToastKey("addedToCart", { type: "cart" });
      onAddedToCart?.();
    } catch {
      setAddError(labels.addToCartErrorLabel);
      emitToastKey("addToCartFailed", { type: "error" });
    } finally {
      addingRef.current = false;
      setAdding(false);
    }
  }, [
    adding,
    internalPickup.branchTracked,
    internalPickup.selectedLocationId,
    labels.addToCartErrorLabel,
    labels.addToCartLabel,
    listing.id,
    listing.inStock,
    onAddedToCart,
    quantity,
    t,
  ]);

  const onDecrease = purchase?.decrease ?? decrease;
  const onIncrease = purchase?.increase ?? increase;
  const atMin = purchase?.atMin ?? quantity <= getMinimumQuantity(listing);
  const atMax = purchase?.atMax ?? (maxQuantity !== null && quantity >= maxQuantity);
  const isAdding = purchase?.adding ?? adding;
  const errorMessage = purchase?.addError ?? addError;
  const successMessage = purchase?.addedMessage ?? addedMessage;
  const pickupBranchTracked = purchase?.pickupBranchTracked ?? internalPickup.branchTracked;
  const pickupLocations = purchase?.pickupLocations ?? internalPickup.locations;
  const pickupLocationsLoading = purchase?.pickupLocationsLoading ?? internalPickup.loading;
  const pickupLocationsLoadError = purchase?.pickupLocationsLoadError ?? internalPickup.loadError;
  const selectedPickupLocationId =
    purchase?.selectedPickupLocationId ?? internalPickup.selectedLocationId;
  const onSelectPickupLocation = purchase?.selectPickupLocation ?? internalPickup.selectLocation;
  const pickupSelectionSatisfied =
    pickupBranchTracked === false || (pickupBranchTracked === true && !!selectedPickupLocationId);
  const stockLabel = purchase?.stockLabel || localStockLabel;
  const onAdd = purchase?.handleAddToCart ?? (() => void handleAddToCart());

  const activeQty = purchase?.quantity ?? quantity;
  const unitPriceNgwee = unitPriceAtQuantity(listing, activeQty);
  const itemSubtotalNgwee = unitPriceNgwee * activeQty;
  const deliveryLineNgwee = typeof deliveryFeeNgwee === "number" ? deliveryFeeNgwee : null;
  const totalPayNgwee = deliveryLineNgwee === null ? null : itemSubtotalNgwee + deliveryLineNgwee;
  const codEligible =
    showCashOnDelivery &&
    codCapNgwee !== null &&
    listing.inStock &&
    (totalPayNgwee ?? itemSubtotalNgwee) <= codCapNgwee;

  const hasSimilarItems = useHasSimilarItems();
  const stockPill = (
    <p
      className={`inline-flex max-w-full rounded-pill border px-2.5 py-0.5 text-sm font-medium ${
        listing.inStock
          ? "border-success bg-success/10 text-text"
          : "border-danger bg-danger/10 text-text"
      }`}
      data-testid="pdp-stock-state"
    >
      {stockLabel}
    </p>
  );

  return (
    <section
      ref={buyBoxRef}
      data-testid="pdp-buy-box"
      data-in-stock={listing.inStock ? "true" : "false"}
      aria-label={labels.buyBoxAriaLabel}
      className="flex flex-col gap-4 rounded border border-border bg-surface p-4"
      style={{ borderRadius: "var(--r)" }}
    >
      <div className="flex flex-wrap items-center gap-2">
        <ConditionBadge condition={listing.condition} label={conditionLabel} />
        {showAuthenticityBadge ? (
          <Badge variant="featured" label={labels.conditionAuthenticityLabel} className="text-xs" />
        ) : null}
        {singleVendor ? (
          <p className="text-sm text-text-2" data-testid="pdp-single-vendor">
            {labels.singleVendorLabel}
          </p>
        ) : null}
      </div>

      <div>
        <p className="text-sm text-text-2">
          {saleUnit === "each"
            ? labels.priceLabel
            : t("pdp.buyBox.pricePerIncrement", {
                quantity: formattedIncrement,
              })}
        </p>
        {/* Unavailable: say so right beside the price instead of below the estimate. */}
        <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-1">
          <PriceBlock ngwee={unitPriceNgwee} />
          {listing.inStock ? null : stockPill}
        </div>
        {compareAtNgwee != null && compareAtNgwee > unitPriceNgwee ? (
          <p className="text-sm text-text-2" data-testid="pdp-compare-at">
            <span className="sr-only">{t("pdp.variants.wasPrice")} </span>
            <s>{formatK(compareAtNgwee)}</s>
          </p>
        ) : null}
        {priceContextLabel ? (
          <p className="mt-1 text-xs font-medium text-text-2" data-testid="pdp-price-context">
            {priceContextLabel}
          </p>
        ) : null}
        {/* Keep a test hook for the formatted price string used by existing tests. */}
        <p className="sr-only" data-testid="pdp-price">
          {formatK(unitPriceNgwee)}
        </p>
        {listing.inStock ? (
          <dl
            className="mt-3 space-y-1 border-t border-border pt-3 text-sm text-text-2"
            data-testid="pdp-total-pay-breakdown"
          >
            <div className="flex justify-between gap-3">
              <dt>{t("pdp.value.totalPay.item", { qty: activeQty })}</dt>
              <dd className="font-medium text-text">{formatK(itemSubtotalNgwee)}</dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt>{t("pdp.value.totalPay.delivery")}</dt>
              <dd className="font-medium text-text">
                {deliveryLineNgwee === null
                  ? t("pdp.value.totalPay.deliveryUnknown")
                  : deliveryLineNgwee === 0
                    ? t("pdp.value.totalPay.deliveryFree")
                    : formatK(deliveryLineNgwee)}
              </dd>
            </div>
            <div className="flex justify-between gap-3 font-semibold text-text">
              <dt>{t("pdp.value.totalPay.total")}</dt>
              <dd data-testid="pdp-total-pay-amount">
                {totalPayNgwee === null
                  ? t("pdp.value.totalPay.totalUnknown")
                  : formatK(totalPayNgwee)}
              </dd>
            </div>
          </dl>
        ) : null}
        {listing.inStock ? (
          <p className="m-0 text-xs text-text-2" data-testid="pdp-payment-methods">
            {t("pdp.value.totalPay.momo")}
            {codEligible
              ? ` ${t("pdp.value.totalPay.codUpTo", { cap: formatKWhole(codCapNgwee, { locale: `${locale}-ZM` }) })}`
              : null}
          </p>
        ) : null}
      </div>

      {seller ? (
        <div data-testid="pdp-buy-box-seller" className="flex flex-col gap-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-sm font-medium text-text">
              <SoldByVendorLabel
                template={String(t.raw("pdp.trust.seller"))}
                locale={locale}
                vendorSlug={seller.vendorSlug}
                vendorName={seller.displayName}
                data-testid="pdp-buy-box-seller-link"
              />
            </p>
            {seller.preferred && preferredBadgeLabel ? (
              <CornerRibbon trust="preferred" trustLabel={preferredBadgeLabel} />
            ) : null}
          </div>
          {seller.ratingLabel ? <p className="text-xs text-text-2">{seller.ratingLabel}</p> : null}
        </div>
      ) : null}

      {listing.inStock ? stockPill : null}

      {leadTimeDays != null ? (
        <p className="text-sm font-medium text-text-2" data-testid="pdp-lead-time">
          {translateMadeToOrder(t, leadTimeDays)}
        </p>
      ) : null}

      {getMinimumQuantity(listing) > 1 ? (
        <p className="text-sm text-text-2" data-testid="pdp-moq">
          {saleUnit === "each"
            ? t("pdp.buyBox.moq", { count: getMinimumQuantity(listing) })
            : t("pdp.buyBox.minimumOrderQuantity", {
                quantity: formattedMinimum,
              })}
        </p>
      ) : null}

      {variantSlot}

      {listing.inStock && pickupBranchTracked !== false ? (
        <PickupLocationPicker
          locations={pickupLocations}
          loading={pickupLocationsLoading}
          loadError={pickupLocationsLoadError}
          selectedLocationId={selectedPickupLocationId}
          onSelect={onSelectPickupLocation}
          labels={pickupLabels}
        />
      ) : null}

      {listing.inStock ? (
        <div className="flex flex-col gap-2">
          <span className="text-sm font-medium text-text">{labels.quantityLabel}</span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              aria-label={labels.decreaseLabel}
              data-testid="pdp-qty-decrease"
              onClick={onDecrease}
              disabled={!listing.inStock || atMin || isAdding}
              className="inline-flex min-h-11 min-w-11 items-center justify-center rounded border border-border bg-bg text-lg disabled:cursor-not-allowed disabled:opacity-50"
            >
              <span aria-hidden="true">{labels.decreaseSymbol}</span>
            </button>
            <output
              data-testid="pdp-qty-value"
              className="min-w-12 text-center font-display text-lg font-semibold tabular-nums"
              aria-live="polite"
              aria-label={`${labels.quantityLabel}: ${formattedQuantity}`}
            >
              {formattedQuantity}
            </output>
            <button
              type="button"
              aria-label={labels.increaseLabel}
              data-testid="pdp-qty-increase"
              onClick={onIncrease}
              disabled={!listing.inStock || atMax || isAdding}
              className="inline-flex min-h-11 min-w-11 items-center justify-center rounded border border-border bg-bg text-lg disabled:cursor-not-allowed disabled:opacity-50"
            >
              <span aria-hidden="true">{labels.increaseSymbol}</span>
            </button>
          </div>
        </div>
      ) : null}

      {listing.inStock ? (
        <div className="flex items-stretch gap-2">
          <Button
            type="button"
            variant="primary"
            size="lg"
            className="min-w-0 flex-1"
            disabled={!listing.inStock || isAdding || !pickupSelectionSatisfied}
            loading={isAdding}
            loadingLabel={labels.addingToCartLabel}
            data-testid="pdp-add-to-cart"
            aria-label={listing.inStock ? labels.addToCartLabel : labels.outOfStockLabel}
            onClick={onAdd}
          >
            {labels.addToCartLabel}
          </Button>
          {wishlistSlot}
        </div>
      ) : (
        <div className="flex items-start gap-2">
          <div className="min-w-0 flex-1">
            {askVergeo ? (
              <NotifyBackInStock
                listingId={listing.id}
                locale={locale}
                similarHref="#pdp-related"
              />
            ) : (
              <div className="flex flex-col gap-2" data-testid="pdp-out-of-stock">
                <p className="m-0 font-display text-lg font-bold text-discount">
                  {t("backInStock.unavailable")}
                </p>
                {hasSimilarItems ? (
                  <a
                    href="#pdp-related"
                    className="inline-flex min-h-11 items-center text-sm font-semibold text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
                  >
                    {t("backInStock.seeSimilar")}
                  </a>
                ) : null}
              </div>
            )}
          </div>
          {wishlistSlot}
        </div>
      )}

      {compareHref && compareLabel ? (
        <Link
          href={compareHref}
          data-testid="pdp-buy-box-compare"
          className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
        >
          {compareLabel}
        </Link>
      ) : null}

      <p className="sr-only" aria-live="polite">
        {successMessage}
      </p>
      {errorMessage ? (
        <p className="text-sm text-danger" role="alert" data-testid="pdp-add-to-cart-error">
          {errorMessage}
        </p>
      ) : null}
      {successMessage ? (
        <p className="text-sm font-medium text-success" data-testid="pdp-add-to-cart-success">
          {successMessage}
        </p>
      ) : null}
    </section>
  );
}
