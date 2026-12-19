import {
  filterAvailable,
  type StorefrontAvailability,
} from "../../../../../lib/storefront-availability";

import type { SearchResponse, TabCounts } from "./results-tabs";

/**
 * Drops closed-vertical hits and keeps the displayed total honest: the visible "all"
 * count for an unfiltered all-kinds search on page 1, otherwise (selected kind or filters,
 * where kind totals ignore the restriction) the API total minus the hits
 * removed from this page. A closed-only match therefore falls through to ZeroResults.
 */
export function withVisibleResults(
  response: SearchResponse,
  availability: StorefrontAvailability,
  tabCounts: TabCounts | null,
  /** True only for an unfiltered "all" search, where kind totals equal the result total. */
  unfilteredAll = false,
): SearchResponse {
  const results = filterAvailable(response.results, availability, (hit) => hit.entity_kind);
  const removed = response.results.length - results.length;
  const total =
    unfilteredAll && tabCounts !== null ? tabCounts.all : Math.max(0, response.total - removed);
  return { ...response, results, total };
}
