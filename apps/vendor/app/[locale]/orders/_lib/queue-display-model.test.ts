import { describe, expect, it } from "vitest";

import {
  filterVendorQueueByStatus,
  ordersForDoThisNow,
  vendorQueueCounts,
  visibleVendorQueueOrders,
} from "./queue-display-model";

import type { OrderQueueItem } from "../_components/orders-queue-client";

function order(
  overrides: Partial<OrderQueueItem> & Pick<OrderQueueItem, "id" | "status">,
): OrderQueueItem {
  return {
    fulfilment: "delivery",
    total_ngwee: 1000,
    item_count: 1,
    preview_title: "Test",
    created_at: "2026-12-01T10:00:00Z",
    available_actions: [],
    urgency: 100,
    ...overrides,
  };
}

describe("vendor queue display model", () => {
  it("excludes cancelled orders from the visible set and All count", () => {
    const rows = visibleVendorQueueOrders([
      order({ id: "a", status: "placed", available_actions: ["confirm"] }),
      order({ id: "b", status: "cancelled" }),
    ]);
    expect(rows).toHaveLength(1);
    expect(rows[0]?.id).toBe("a");
    expect(vendorQueueCounts(rows).all).toBe(1);
  });

  it("keeps needs_action aligned with available_actions on visible orders", () => {
    const visible = visibleVendorQueueOrders([
      order({ id: "a", status: "placed", available_actions: ["confirm"], urgency: 0 }),
      order({ id: "b", status: "cancelled", available_actions: ["confirm"] }),
      order({ id: "c", status: "confirmed", available_actions: ["pack"], urgency: 10 }),
    ]);
    expect(vendorQueueCounts(visible).needs_action).toBe(2);
    const needs = filterVendorQueueByStatus(visible, "needs_action");
    expect(needs.map((row) => row.id)).toEqual(["a", "c"]);
  });

  it("drops a finished order from Do this now even if pack is still offered", () => {
    const rows = ordersForDoThisNow([
      order({
        id: "2d9521a0-0000-4000-8000-000000000001",
        status: "completed",
        available_actions: ["pack"],
        preview_title: "Finished lamp",
      }),
      order({ id: "live", status: "confirmed", available_actions: ["pack"] }),
    ]);
    expect(rows.map((row) => row.id)).toEqual(["live"]);
  });
});
