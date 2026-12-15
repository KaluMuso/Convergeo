import { PRODUCT_REVALIDATE_SECONDS } from "../app/[locale]/(shop)/_components/pdp/fetch-product";

/** Align review list ISR with the PDP segment (avoid a shorter 60s stale window). */
export const PRODUCT_REVIEWS_REVALIDATE_SECONDS = PRODUCT_REVALIDATE_SECONDS;

export const PRODUCT_REVIEWS_LIST_CACHE_TAG = "reviews";

export function productReviewsCacheTag(productId: string): string {
  return `${PRODUCT_REVIEWS_LIST_CACHE_TAG}:${productId}`;
}
