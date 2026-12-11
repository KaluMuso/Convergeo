import { describe, expect, it } from "vitest";

import { mapCartCheckLinesToNotices } from "./use-cart-recheck-on-return";

describe("mapCartCheckLinesToNotices", () => {
  it("maps a price increase", () => {
    const snap = new Map([["l1", { unit_price_ngwee: 1000, qty: 1 }]]);
    const notices = mapCartCheckLinesToNotices(
      [
        {
          listing_id: "l1",
          current_price_ngwee: 1200,
          stock_available: 3,
          listing_status: "active",
          changed: true,
        },
      ],
      snap,
    );
    expect(notices).toHaveLength(1);
    expect(notices[0]?.kind).toBe("price_changed");
  });

  it("ignores unchanged lines", () => {
    const notices = mapCartCheckLinesToNotices(
      [
        {
          listing_id: "l1",
          current_price_ngwee: 1000,
          stock_available: 3,
          listing_status: "active",
          changed: false,
        },
      ],
      new Map([["l1", { unit_price_ngwee: 1000, qty: 1 }]]),
    );
    expect(notices).toHaveLength(0);
  });
});
