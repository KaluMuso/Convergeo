import { PageStateBoundary } from "@vergeo/ui/src/page-state-boundary";

/**
 * Shared marketing/legal/help loading shell — keeps AppHeader chrome from the
 * parent layout while main content streams in.
 */
export function MarketingRouteLoading() {
  return (
    <PageStateBoundary state="loading" mainId="marketing-main" data-testid="marketing-loading" />
  );
}
