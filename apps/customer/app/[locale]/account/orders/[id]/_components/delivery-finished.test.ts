import { describe, expect, it } from "vitest";

import { isDeliveryFinished } from "./delivery-finished";

describe("isDeliveryFinished", () => {
  it("hides door payment once the courier delivered or the order completed", () => {
    expect(isDeliveryFinished("shipped", "delivered")).toBe(true);
    expect(isDeliveryFinished("completed", "picked_up")).toBe(true);
    expect(isDeliveryFinished("cancelled", null)).toBe(true);
  });

  it("keeps door payment while the delivery is in flight", () => {
    expect(isDeliveryFinished("ready", "accepted")).toBe(false);
    expect(isDeliveryFinished("shipped", "picked_up")).toBe(false);
    expect(isDeliveryFinished("ready", undefined)).toBe(false);
  });
});
