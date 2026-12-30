import { describe, expect, it } from "vitest";

import { needsVendorAction, orderNextStep } from "./order-guidance";
import {
  filterVendorQueueByStatus,
  vendorQueueCounts,
  visibleVendorQueueOrders,
} from "./queue-display-model";

import type { OrderQueueItem } from "../_components/orders-queue-client";

function queueOrder(
  overrides: Partial<OrderQueueItem> & Pick<OrderQueueItem, "id">,
): OrderQueueItem {
  return {
    status: "placed",
    fulfilment: "delivery",
    total_ngwee: 45_000,
    item_count: 1,
    preview_title: "Cement bags",
    created_at: "2026-12-30T08:00:00Z",
    available_actions: [],
    urgency: 50,
    ...overrides,
  };
}

describe("placed order payment hint (orderNextStep)", () => {
  it("shows waiting for payment when confirm is not offered", () => {
    expect(
      orderNextStep({
        status: "placed",
        fulfilment: "delivery",
        available_actions: [],
      }),
    ).toBe("awaitBuyerPayment");
    expect(
      needsVendorAction({
        status: "placed",
        fulfilment: "delivery",
        available_actions: [],
      }),
    ).toBe(false);
  });

  it("keeps accept-or-reject when confirm is available (paid Mobile Money)", () => {
    expect(
      orderNextStep({
        status: "placed",
        fulfilment: "delivery",
        available_actions: ["confirm", "reject"],
      }),
    ).toBe("confirm");
    expect(
      needsVendorAction({
        status: "placed",
        fulfilment: "delivery",
        available_actions: ["confirm", "reject"],
      }),
    ).toBe(true);
  });

  it("keeps accept-or-reject for cash orders that can be confirmed", () => {
    expect(
      orderNextStep({
        status: "placed",
        fulfilment: "pickup",
        available_actions: ["confirm"],
      }),
    ).toBe("confirm");
  });

  it("falls back to accept-or-reject when available_actions is missing", () => {
    expect(orderNextStep({ status: "placed", fulfilment: "delivery" })).toBe("confirm");
  });
});

describe("placed order payment hint (queue tabs)", () => {
  it("lists unpaid placed orders under New and All, not under Needs action", () => {
    const unpaid = queueOrder({
      id: "ord-unpaid-momo",
      available_actions: [],
    });
    const paid = queueOrder({
      id: "ord-paid-ready",
      available_actions: ["confirm"],
      urgency: 0,
    });
    const visible = visibleVendorQueueOrders([unpaid, paid]);

    expect(vendorQueueCounts(visible)).toMatchObject({
      all: 2,
      needs_action: 1,
      placed: 2,
    });
    expect(filterVendorQueueByStatus(visible, "needs_action").map((row) => row.id)).toEqual([
      "ord-paid-ready",
    ]);
    expect(filterVendorQueueByStatus(visible, "placed").map((row) => row.id)).toEqual([
      "ord-unpaid-momo",
      "ord-paid-ready",
    ]);
    expect(filterVendorQueueByStatus(visible, "all").map((row) => row.id)).toEqual([
      "ord-unpaid-momo",
      "ord-paid-ready",
    ]);
  });
});
