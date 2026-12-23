import type { OrderQueueItem } from "../_components/orders-queue-client";

/** Terminal orders hidden from the vendor queue list (badge counts use the same set). */
export const VENDOR_QUEUE_HIDDEN_STATUSES = new Set(["cancelled"]);

/**
 * Finished orders must not sit under Home "Do this now", even if a saved
 * dashboard or a stale action list still says the seller should pack them.
 */
export const HOME_FINISHED_STATUSES = new Set(["completed", "cancelled"]);

export function ordersForDoThisNow(orders: OrderQueueItem[]): OrderQueueItem[] {
  return orders.filter((order) => !HOME_FINISHED_STATUSES.has(order.status));
}

export type VendorQueueStatusFilter =
  "all" | "needs_action" | "placed" | "confirmed" | "processing" | "ready" | "shipped";

export function isVisibleInVendorQueue(order: Pick<OrderQueueItem, "status">): boolean {
  return !VENDOR_QUEUE_HIDDEN_STATUSES.has(order.status);
}

export function visibleVendorQueueOrders(orders: OrderQueueItem[]): OrderQueueItem[] {
  return orders.filter(isVisibleInVendorQueue);
}

function needsAction(order: OrderQueueItem): boolean {
  return order.available_actions.length > 0;
}

export function sortNeedsActionOrders(orders: OrderQueueItem[]): OrderQueueItem[] {
  return [...orders].sort(
    (a, b) => a.urgency - b.urgency || a.created_at.localeCompare(b.created_at),
  );
}

export function filterVendorQueueByStatus(
  orders: OrderQueueItem[],
  status: VendorQueueStatusFilter,
): OrderQueueItem[] {
  if (status === "all") {
    return orders;
  }
  if (status === "needs_action") {
    return sortNeedsActionOrders(orders.filter(needsAction));
  }
  return orders.filter((order) => order.status === status);
}

export type VendorQueueTabCounts = {
  all: number;
  needs_action: number;
  placed: number;
  confirmed: number;
  processing: number;
  ready: number;
  shipped: number;
};

/** Mirror dashboard `queue_counts`, but only for orders the queue UI would list. */
export function vendorQueueCounts(orders: OrderQueueItem[]): VendorQueueTabCounts {
  const counts: VendorQueueTabCounts = {
    all: orders.length,
    needs_action: 0,
    placed: 0,
    confirmed: 0,
    processing: 0,
    ready: 0,
    shipped: 0,
  };
  for (const order of orders) {
    if (order.status === "placed") counts.placed += 1;
    else if (order.status === "confirmed") counts.confirmed += 1;
    else if (order.status === "processing") counts.processing += 1;
    else if (order.status === "ready") counts.ready += 1;
    else if (order.status === "shipped") counts.shipped += 1;
    if (needsAction(order)) {
      counts.needs_action += 1;
    }
  }
  return counts;
}
