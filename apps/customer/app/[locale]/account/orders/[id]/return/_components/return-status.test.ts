import { describe, expect, it } from "vitest";

import { returnStatusKey } from "./return-status";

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
