import { formatK } from "@vergeo/i18n";

import { IconHeart, IconPlus } from "./icons";
import { PriceBlock } from "./price-block";
import { StarRating } from "./star-rating";

import type { ReactNode } from "react";

export type ProductCardDensity = "default" | "compact";

export type ProductCardProps = {
  as?: "article" | "div";
  title: string;
  vendorLabel: ReactNode;
  media?: ReactNode;
  categoryColor?: string;
  badge?: ReactNode;
  /** Null when the product has no priced offer right now — never coerce to 0. */
  ngwee: number | null;
  oldNgwee?: number;
  savingsLabel?: string;
  /** Pre-formatted discount chip on the image, e.g. "−38%". Parent owns the copy. */
  discountLabel?: ReactNode;
  rating: number;
  reviewCount: number;
  noReviewsLabel?: ReactNode;
  reviewCountLabel?: string;
  /** Required for a11y when `onQuickAdd` is provided. */
  quickAddLabel: string;
  /** Required for a11y when `onWishlistToggle` is provided. */
  wishlistLabel: string;
  onQuickAdd?: () => void;
  onWishlistToggle?: () => void;
  isWishlisted?: boolean;
  /**
   * Polite status text announced after wishlist toggles (e.g. “Saved to wishlist”).
   * Parent owns the string so ProductCard stays RSC-safe.
   */
  wishlistStatusAnnouncement?: string;
  skeleton?: boolean;
  className?: string;
  /** Accessible label for the empty media stage when no image is provided. */
  mediaEmptyLabel?: string;
  /** Layout density — compact for dense rails / search product grids. */
  density?: ProductCardDensity;
  /** Dims the card when the listing is unavailable (honest OOS styling). */
  unavailable?: boolean;
  /** Optional secondary meta (fulfillment, etc.) — never invent content here. */
  meta?: ReactNode;
  /** One trust ribbon, pinned flush to the lower-left of the media. */
  ribbon?: ReactNode;
  /** Up to two signal badges under the title (parent enforces the cap). */
  signals?: ReactNode;
};

/** Longest formatted price (e.g. "K1,234.56") that still fits beside the plus at 360px. */
const STACK_PRICE_CHARS = 10;

function cx(...parts: Array<string | false | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

function ProductCardSkeleton({ className }: { className?: string }) {
  return (
    <article
      className={cx(
        "v-card v-card--static flex min-w-0 flex-col overflow-hidden rounded-lg border border-border bg-surface shadow-1",
        className,
      )}
      data-testid="product-card-skeleton"
      aria-busy="true"
    >
      <div className="aspect-[4/3] w-full animate-[shimmer_1.4s_ease-in-out_infinite] bg-bg-2 motion-reduce:animate-none" />
      <div className="flex flex-col gap-2 p-[var(--card-pad,var(--sp-3))]">
        <div className="h-3.5 w-2/5 rounded-pill bg-bg-2" />
        <div className="h-4 w-[90%] rounded-sm bg-bg-2" />
        <div className="h-3.5 w-3/5 rounded-sm bg-bg-2" />
        <div className="h-5 w-1/2 rounded-sm bg-bg-2" />
      </div>
    </article>
  );
}

/**
 * Marketplace product card — surface stage, clamped title, price emphasis.
 * Wishlist / quick-add render only when handlers are provided (no dead affordances).
 */
export function ProductCard({
  as: Component = "article",
  title,
  vendorLabel,
  media,
  categoryColor,
  badge,
  ngwee,
  oldNgwee,
  savingsLabel,
  discountLabel,
  rating,
  reviewCount,
  noReviewsLabel,
  reviewCountLabel,
  quickAddLabel,
  wishlistLabel,
  onQuickAdd,
  onWishlistToggle,
  isWishlisted = false,
  wishlistStatusAnnouncement,
  skeleton = false,
  className,
  mediaEmptyLabel,
  density = "default",
  unavailable = false,
  meta,
  ribbon,
  signals,
}: ProductCardProps) {
  if (skeleton) {
    return <ProductCardSkeleton className={className} />;
  }

  const compact = density === "compact";
  // A price too wide to sit beside the 44px plus (about 98px at 360px) takes the full row and
  // the plus drops underneath it, so the price is never squeezed or clipped.
  const stackPrice = ngwee != null && formatK(ngwee).length > STACK_PRICE_CHARS;

  return (
    <Component
      className={cx(
        "v-card v-card--product group flex min-w-0 flex-col overflow-hidden rounded-lg border border-border bg-surface",
        unavailable && "opacity-80",
        className,
      )}
      data-testid="product-card"
      data-density={density}
      data-unavailable={unavailable ? "true" : "false"}
      data-category-color={categoryColor ? "true" : undefined}
    >
      <div className="v-card__media relative aspect-[4/3] bg-bg-2">
        {media ?? (
          <div
            className="flex h-full w-full items-center justify-center bg-gradient-to-br from-bg-2 to-border/40"
            data-testid="product-card-media-empty"
            role={mediaEmptyLabel ? "img" : undefined}
            aria-label={mediaEmptyLabel}
            aria-hidden={mediaEmptyLabel ? undefined : true}
          >
            <span className="h-12 w-16 rounded border border-dashed border-border/80 bg-surface/40" />
          </div>
        )}
        {badge || discountLabel ? (
          <div className={cx("absolute z-[1] flex flex-col items-start gap-1", "left-1.5 top-1.5")}>
            {discountLabel ? (
              <span className="v-card__discount" data-testid="product-card-discount">
                {discountLabel}
              </span>
            ) : null}
            {badge}
          </div>
        ) : null}
        {ribbon ? (
          <div
            className="absolute bottom-0 left-0 z-[1] max-w-[75%]"
            data-testid="product-card-ribbon"
          >
            {ribbon}
          </div>
        ) : null}
        {onWishlistToggle ? (
          <button
            type="button"
            aria-label={wishlistLabel}
            aria-pressed={isWishlisted}
            onClick={(event) => {
              event.preventDefault();
              event.stopPropagation();
              onWishlistToggle();
            }}
            data-testid="product-card-wishlist"
            className="v-card__action v-card__action--icon v-card__reveal absolute right-2 top-2 z-[1] inline-flex min-h-11 min-w-11 items-center justify-center rounded-full text-text-2 shadow-1 hover:text-primary"
          >
            <IconHeart
              filled={isWishlisted}
              className={isWishlisted ? "text-discount" : undefined}
            />
          </button>
        ) : null}
        {wishlistStatusAnnouncement ? (
          <span
            className="sr-only"
            aria-live="polite"
            aria-atomic="true"
            data-testid="product-card-wishlist-status"
          >
            {wishlistStatusAnnouncement}
          </span>
        ) : null}
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-0.5 p-[var(--card-pad,var(--sp-2))]">
        <h3 className={cx("v-card__title m-0 line-clamp-2", compact && "v-card__title--compact")}>
          {title}
        </h3>
        {signals ? <div data-testid="product-card-signals">{signals}</div> : null}
        {/* Stars only when real reviews exist: no "no reviews" filler, no zero-star rows. */}
        {reviewCount > 0 ? (
          <StarRating
            value={rating}
            reviewCount={reviewCount}
            reviewCountLabel={reviewCountLabel}
          />
        ) : null}
        {/* Price and seller share one block; the 44px plus is pinned to the bottom right of the card,
            so it lines up across a row and adds no row of its own. A price too wide to sit beside the plus takes the full width and
            the plus moves down onto the seller's line. */}
        <div
          className="grid min-w-0 flex-1 grid-cols-[minmax(0,1fr)_auto] grid-rows-[auto_1fr] gap-x-1"
          data-testid="product-card-price-row"
          data-stacked={stackPrice ? "true" : undefined}
        >
          {ngwee != null ? (
            <PriceBlock
              ngwee={ngwee}
              oldNgwee={oldNgwee}
              savingsLabel={savingsLabel}
              className={cx("col-start-1 row-start-1 min-w-0", stackPrice && "col-span-2")}
            />
          ) : null}
          <div className="col-start-1 row-start-2 flex min-w-0 flex-col gap-0.5 self-end">
            <div className="v-card__vendor m-0 line-clamp-2 min-h-6 min-w-0 break-words">
              {vendorLabel}
            </div>
            {meta ? <div className="text-xs text-text-2">{meta}</div> : null}
          </div>
          {onQuickAdd ? (
            <button
              type="button"
              onClick={(event) => {
                event.preventDefault();
                event.stopPropagation();
                onQuickAdd();
              }}
              aria-label={`${quickAddLabel}: ${title}`}
              data-testid="product-card-quick-add"
              className={cx(
                "v-card__action v-card__action--primary",
                "col-start-2 -mb-1 inline-flex h-11 min-h-11 w-11 min-w-11 shrink-0 items-center justify-center self-end rounded-full p-0 shadow-1",
                stackPrice ? "row-start-2" : "row-span-2 row-start-1",
              )}
            >
              <IconPlus className="h-6 w-6" />
            </button>
          ) : null}
        </div>
      </div>
    </Component>
  );
}
