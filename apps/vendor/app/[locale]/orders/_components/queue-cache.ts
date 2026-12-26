/** Where the orders list keeps its saved copy. No imports, so any page can clear it cheaply. */
export const QUEUE_CACHE_KEY = "vergeo5.vendor.orders.queue.v1";

/** Forget the saved copy of the orders list (sign-out on a shared phone). */
export function clearQueueCache(): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    window.localStorage.removeItem(QUEUE_CACHE_KEY);
  } catch {
    // Storage blocked: nothing to forget.
  }
}
