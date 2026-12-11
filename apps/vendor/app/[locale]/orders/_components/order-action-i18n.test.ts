import { describe, expect, it } from "vitest";

import vendorMessages from "../../../../../../packages/i18n/messages/en/vendor.json";

import type { VendorActionName } from "./action-bar";

const VENDOR_ACTIONS: VendorActionName[] = [
  "confirm",
  "reject",
  "pack",
  "ship",
  "ready_for_pickup",
  "ready_for_collection",
];

describe("vendor order action helper copy", () => {
  it("defines orders.actions.after.* for every action button (no raw keys on screen)", () => {
    const after = vendorMessages.orders.actions.after as Record<string, string>;
    for (const action of VENDOR_ACTIONS) {
      const text = after[action];
      expect(text, `missing vendor.orders.actions.after.${action}`).toBeTruthy();
      expect(text).not.toMatch(/^orders\.actions\.after\./);
    }
  });
});
