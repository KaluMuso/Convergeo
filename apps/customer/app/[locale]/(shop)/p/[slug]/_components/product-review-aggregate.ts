/**
 * Product JSON-LD AggregateRating helpers.
 *
 * Authoritative source: published review rows returned by GET /reviews?product_id=
 * (plus matching ``rating_avg`` / ``rating_count`` on that same payload). The list is
 * the source of truth for the PDP header chip — never show ``reviews_summary`` from
 * GET /products when the review list is empty (stale aggregate guard).
 */

export type ProductReviewAggregate = {
  rating_avg: number | null;
  rating_count: number;
};

export type JsonLdAggregateRating = {
  ratingValue: number;
  reviewCount: number;
};

export type ProductReviewsSummary = ProductReviewAggregate;

/**
 * Derive the PDP rating chip from the fetched review list. When the list is empty we
 * emit zero reviews even if a stale aggregate or product summary still shows a count.
 */
export function productReviewAggregateFromList(
  items: ReadonlyArray<{ rating: number }>,
  fromReviews: ProductReviewAggregate | null | undefined,
): ProductReviewAggregate {
  if (items.length === 0) {
    return { rating_avg: null, rating_count: 0 };
  }
  if (
    fromReviews &&
    fromReviews.rating_count > 0 &&
    fromReviews.rating_count === items.length &&
    fromReviews.rating_avg != null
  ) {
    return fromReviews;
  }
  const sum = items.reduce((total, row) => total + row.rating, 0);
  return {
    rating_avg: Math.round((sum / items.length) * 10) / 10,
    rating_count: items.length,
  };
}

/**
 * Emit schema.org AggregateRating only when genuine values exist:
 * count > 0 and rating in [1, 5].
 */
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
