/**
 * Product JSON-LD AggregateRating helpers.
 *
 * Authoritative source: ``review_aggregates`` for the product (exposed on
 * GET /products/:slug as `reviews_summary` and on GET /reviews?product_id= as
 * `rating_avg` / `rating_count`) — arithmetic mean over the full published set.
 * Never use a UI page sample size as reviewCount.
 */

export type ProductReviewAggregate = {
  rating_avg: number | null;
  rating_count: number;
};

export type JsonLdAggregateRating = {
  ratingValue: number;
  reviewCount: number;
};

/**
 * Emit schema.org AggregateRating only when genuine values exist:
 * count > 0 and rating in [1, 5].
 */
/** Prefer live review payload; fall back to product ``reviews_summary`` from the API. */
export function coalesceProductReviewAggregate(
  fromReviews: ProductReviewAggregate | null | undefined,
  fromProduct: ProductReviewsSummary | null | undefined,
): ProductReviewAggregate {
  if (fromReviews && fromReviews.rating_count > 0) {
    return fromReviews;
  }
  if (fromProduct && fromProduct.rating_count > 0) {
    return {
      rating_avg: fromProduct.rating_avg,
      rating_count: fromProduct.rating_count,
    };
  }
  return fromReviews ?? { rating_avg: null, rating_count: 0 };
}

export type ProductReviewsSummary = ProductReviewAggregate;

export function productAggregateRatingForJsonLd(
  aggregate: ProductReviewAggregate | null | undefined,
): JsonLdAggregateRating | null {
  if (!aggregate) {
    return null;
  }
  const { rating_avg: ratingAvg, rating_count: ratingCount } = aggregate;
  if (
    typeof ratingCount !== "number" ||
    !Number.isInteger(ratingCount) ||
    ratingCount <= 0 ||
    typeof ratingAvg !== "number" ||
    !Number.isFinite(ratingAvg) ||
    ratingAvg < 1 ||
    ratingAvg > 5
  ) {
    return null;
  }
  return { ratingValue: ratingAvg, reviewCount: ratingCount };
}
