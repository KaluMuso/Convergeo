import {
  filterAvailable,
  type StorefrontAvailability,
} from "../../../../../lib/storefront-availability";

import type { SearchResponse, TabCounts } from "./results-tabs";

/**
 * Drops closed-vertical hits and keeps the displayed total honest: the visible "all"
 * count when the API sent kind totals (page 1), otherwise the API total minus the hits
 * removed from this page. A closed-only match therefore falls through to ZeroResults.
 */
export function withVisibleResults(
  response: SearchResponse,
  availability: StorefrontAvailability,
  tabCounts: TabCounts | null,
): SearchResponse {
  const results = filterAvailable(response.results, availability, (hit) => hit.entity_kind);
  const removed = response.results.length - results.length;
  const total = tabCounts !== null ? tabCounts.all : Math.max(0, response.total - removed);
  return { ...response, results, total };
}
