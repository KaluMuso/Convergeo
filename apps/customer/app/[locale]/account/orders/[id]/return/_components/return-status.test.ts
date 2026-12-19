import { describe, expect, it } from "vitest";

import { existingReturnStatus, returnStatusKey } from "./return-status";

describe("returnStatusKey", () => {
  it.each([
    ["requested", "waiting"],
    ["awaiting_hand_refund", "accepted"],
    ["completed", "refunded"],
    ["rejected", "notAccepted"],
  ])("maps %s to %s", (status, key) => {
    expect(returnStatusKey(status)).toBe(key);
  });

  it("returns null for unknown or missing statuses", () => {
    expect(returnStatusKey("something_else")).toBeNull();
    expect(returnStatusKey(null)).toBeNull();
    expect(returnStatusKey(undefined)).toBeNull();
  });
});

describe("existingReturnStatus", () => {
  const row = (order_item_id: string, status: string) => ({ order_item_id, status });

  it("prefers a live return over an earlier rejected attempt, in either order", () => {
    expect(
      existingReturnStatus([row("i1", "rejected"), row("i1", "awaiting_hand_refund")], "i1"),
    ).toBe("awaiting_hand_refund");
    expect(existingReturnStatus([row("i1", "completed"), row("i1", "rejected")], "i1")).toBe(
      "completed",
    );
  });

  it("shows rejected when every attempt was rejected", () => {
    expect(existingReturnStatus([row("i1", "rejected"), row("i1", "rejected")], "i1")).toBe(
      "rejected",
    );
  });

  it("ignores other items and returns null when there is no return", () => {
    expect(existingReturnStatus([row("i2", "completed")], "i1")).toBeNull();
    expect(existingReturnStatus([], "i1")).toBeNull();
  });
});
