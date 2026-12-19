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
import {
  selectWholesaleUnitPriceNgwee,
  type ApiPriceTier,
} from "../../../../../lib/wholesale-pricing";
import { useWholesaleEligibility } from "../../../../../lib/use-wholesale-eligibility";
import { SoldByVendorLabel } from "../seller-name-link";

import { WholesaleTierLadder } from "./wholesale-tier-ladder";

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
  condition: ListingCondition;
  productClass?: string;
  stockMode: "tracked" | "always_available";
  stockQty: number | null;
  /** platform_config low_stock_threshold from the public config API; null/undefined = no low-stock label. */
  lowStockThreshold?: number | null;
  moq: number;
  wholesale?: boolean;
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
  codCapNgwee?: number;
  wishlistSlot?: ReactNode;
  /** Colour/size picker, rendered above pickup + quantity. */
  variantSlot?: ReactNode;
  /** Struck-through "was" price for the chosen variant, in ngwee. */
  compareAtNgwee?: number | null;
  wholesaleTiers?: readonly ApiPriceTier[] | null;
  locale?: string;
};

export function getMinimumQuantity(
  listing: BuyBoxListing,
  options?: { wholesaleEligible?: boolean; listingWholesale?: boolean },
): number {
  const moq =
    options?.wholesaleEligible && options?.listingWholesale ? Math.max(1, listing.moq) : 1;
  return Math.max(1, moq, resolveMinimumSteps(listing.minSteps));
}

function wholesaleContext(
  listing: BuyBoxListing,
  wholesaleEligible: boolean,
): { wholesaleEligible: boolean; listingWholesale: boolean } {
  return {
    wholesaleEligible,
    listingWholesale: Boolean(listing.wholesale),
  };
}

export function getMaxQuantity(
  listing: BuyBoxListing,
  opts?: { wholesaleEligible?: boolean },
): number | null {
  const minimum = getMinimumQuantity(
    listing,
    wholesaleContext(listing, opts?.wholesaleEligible ?? false),
  );
  if (!listing.inStock) {
    return minimum;
  }
  if (listing.productClass === "E" || listing.leadTimeDays != null) {
    const capacity = listing.vendorCapacityPerWeek;
    if (typeof capacity === "number" && capacity > 0) {
      return Math.max(minimum, capacity);
    }
    return 99;
  }
  if (listing.stockMode === "always_available") {
    return 99;
  }
  if (listing.stockQty === null) {
    return 99;
  }
  return Math.max(minimum, listing.stockQty);
}

export function clampQuantity(
  value: number,
  listing: BuyBoxListing,
  opts?: { wholesaleEligible?: boolean },
): number {
  const ctx = wholesaleContext(listing, opts?.wholesaleEligible ?? false);
  const min = getMinimumQuantity(listing, ctx);
  const max = getMaxQuantity(listing, opts);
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
  wholesaleTiers,
  deliveryFeeNgwee,
  codCapNgwee = 50_000,
  locale = "en",
}: BuyBoxProps) {
  const t = useTranslations("catalog");
  const wholesaleEligible = useWholesaleEligibility();
  const { askVergeo } = usePilotHideConfig();
  const listingWholesale = Boolean(listing.wholesale);
  const [quantity, setQuantity] = useState(() =>
    clampQuantity(
      getMinimumQuantity(listing, wholesaleContext(listing, wholesaleEligible)),
      listing,
      { wholesaleEligible },
    ),
  );
  const [adding, setAdding] = useState(false);
  const addingRef = useRef(false);
  const [addedMessage, setAddedMessage] = useState<string | null>(null);
  const [addError, setAddError] = useState<string | null>(null);
  // Only used when `purchase` is not supplied (standalone-listing path) —
  // when it is, the caller's useListingPurchase() already owns this state.
  const internalPickup = usePickupLocationSelection(purchase ? null : listing.id);

  const maxQuantity = useMemo(
    () => getMaxQuantity(listing, { wholesaleEligible }),
    [listing, wholesaleEligible],
  );
  const activeQty = purchase?.quantity ?? quantity;
  const displayUnitNgwee = useMemo(() => {
    const tiers = wholesaleTiers ?? [];
    if (!wholesaleEligible || tiers.length === 0) {
      return listing.priceNgwee;
    }
    return selectWholesaleUnitPriceNgwee(listing.priceNgwee, activeQty, tiers, true);
  }, [activeQty, listing.priceNgwee, wholesaleEligible, wholesaleTiers]);
  const unitLabels: SaleUnitLabels = useMemo(() => catalogSaleUnitLabels(t), [t]);
  const saleUnit = resolveSaleUnit(listing.saleUnit);
  const formattedQuantity = formatListingQuantity(
    purchase?.quantity ?? quantity,
    saleUnit,
    listing.unitStepMilli,
    locale,
    unitLabels,
  );
  const minimumQuantity = getMinimumQuantity(listing, wholesaleContext(listing, wholesaleEligible));
  const formattedMinimum = formatListingQuantity(
    minimumQuantity,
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
    setQuantity((current) => clampQuantity(current - 1, listing, { wholesaleEligible }));
  }, [listing]);

  const increase = useCallback(() => {
    setQuantity((current) => clampQuantity(current + 1, listing, { wholesaleEligible }));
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
  const atMin =
    purchase?.atMin ??
    quantity <= getMinimumQuantity(listing, wholesaleContext(listing, wholesaleEligible));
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

  const itemSubtotalNgwee = displayUnitNgwee * activeQty;
  const deliveryLineNgwee = typeof deliveryFeeNgwee === "number" ? deliveryFeeNgwee : null;
  const totalPayNgwee = deliveryLineNgwee === null ? null : itemSubtotalNgwee + deliveryLineNgwee;
  const codEligible = listing.inStock && (totalPayNgwee ?? itemSubtotalNgwee) <= codCapNgwee;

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
          <PriceBlock ngwee={displayUnitNgwee} />
          {listing.inStock ? null : stockPill}
        </div>
        {compareAtNgwee != null && compareAtNgwee > listing.priceNgwee ? (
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
          {formatK(listing.priceNgwee)}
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
            {codEligible ? ` ${t("pdp.value.totalPay.codSuffix")}` : null}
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

      <WholesaleTierLadder
        basePriceNgwee={listing.priceNgwee}
        tiers={wholesaleTiers ?? []}
        wholesaleEligible={wholesaleEligible && listingWholesale}
        className="mt-1"
      />

      {minimumQuantity > 1 ? (
        <p className="text-sm text-text-2" data-testid="pdp-moq">
          {saleUnit === "each"
            ? t("pdp.buyBox.moq", { count: minimumQuantity })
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
