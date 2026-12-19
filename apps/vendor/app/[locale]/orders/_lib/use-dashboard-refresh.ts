"use client";

import { useVisiblePolling } from "@vergeo/ui/src/use-visible-polling";

import type { VendorDashboard } from "../_components/orders-queue-client";

/** How often the Home screen re-reads the dashboard while the tab is visible. */
export const HOME_DASHBOARD_POLL_MS = 30_000;

type DashboardSource = { getDashboard: () => Promise<VendorDashboard> };

/**
 * Keep the Home order count live. The Orders list already polls; without this a
 * seller who leaves Home open sees "0 orders waiting" while Orders shows the new
 * order (#1576). A failed poll keeps the last good data and tries again next tick.
 */
export function useDashboardRefresh(
  source: DashboardSource,
  onData: (dashboard: VendorDashboard) => void,
  enabled: boolean,
  intervalMs: number = HOME_DASHBOARD_POLL_MS,
): void {
  useVisiblePolling(
    async () => {
      onData(await source.getDashboard());
    },
    intervalMs,
    enabled,
  );
}
