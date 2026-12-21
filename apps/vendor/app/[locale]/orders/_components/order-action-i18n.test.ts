import { readFileSync } from "node:fs";
import { resolve } from "node:path";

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

  it("asks the rider question for delivery orders and the collect question only for pickup (#1577)", () => {
    const titles = vendorMessages.queue.sheet.titles as Record<string, string>;
    expect(titles.ready_for_collection).toMatch(/rider/i);
    expect(titles.ready_for_collection).not.toMatch(/collect/i);
    expect(titles.ready_for_pickup).toMatch(/collect/i);
    expect(titles.ready_for_pickup).not.toMatch(/rider/i);
  });

  it("keeps the confirm dialog wording in step with the action button in every language", () => {
    for (const locale of ["en", "bem", "nya"]) {
      const messages = JSON.parse(
        readFileSync(
          resolve(__dirname, `../../../../../../packages/i18n/messages/${locale}/vendor.json`),
          "utf8",
        ),
      ) as typeof vendorMessages;
      const titles = messages.queue.sheet.titles as Record<string, string>;
      expect(titles.ready_for_collection, locale).toMatch(/rider/i);
      expect(titles.ready_for_collection, locale).not.toMatch(/collect/i);
      expect(titles.ready_for_pickup, locale).toMatch(/collect/i);
    }
  });
});
