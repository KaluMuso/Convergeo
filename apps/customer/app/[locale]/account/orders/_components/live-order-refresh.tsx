"use client";

import { useVisiblePolling } from "@vergeo/ui/src/use-visible-polling";
import { useRouter } from "next/navigation";

/** Statuses after which nothing more will change on the buyer's page. */
export const LIVE_ORDER_TERMINAL_STATUSES = ["completed", "cancelled", "refunded"] as const;

export const LIVE_ORDER_POLL_MS = 20_000;

/**
 * Re-renders the server-rendered order page every 20s while the tab is visible,
 * so the timeline and status move without a manual refresh. Renders nothing.
 */
export function LiveOrderRefresh({ status }: { status: string }) {
  const router = useRouter();
  const live = !(LIVE_ORDER_TERMINAL_STATUSES as readonly string[]).includes(status);
  useVisiblePolling(() => router.refresh(), LIVE_ORDER_POLL_MS, live);
  return null;
}
