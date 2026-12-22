import { describe, expect, it } from "vitest";

import {
  buildCartUnavailableHighlightParam,
  collectUnavailableListingIds,
  conflictListingIdsOnlyInConflicts,
  parseHighlightListingIds,
} from "./cart-unavailable";

import type { CartResponse, ChangeNotice } from "./mini-cart-drawer";

const baseCart = (overrides: Partial<CartResponse> = {}): CartResponse => ({
  cart_id: "c1",
  items: [
    {
      id: "line-a",
      listing_id: "listing-a",
      vendor_id: "v1",
      qty: 1,
      unit_price_ngwee: 10_000,
      wholesale: false,
      line_total_ngwee: 10_000,
      title_override: "Sample",
    },
  ],
  vendor_groups: [],
  subtotal_ngwee: 10_000,
  conflicts: [],
  ...overrides,
});

describe("cart-unavailable helpers", () => {
  it("collects out_of_stock notices and unavailable conflicts", () => {
    const notices: ChangeNotice[] = [
      {
        listing_id: "listing-oos",
        kind: "out_of_stock",
        requested_qty: 1,
        available_qty: 0,
        snapshot_price_ngwee: 1,
        current_price_ngwee: 1,
      },
    ];
    const cart = baseCart({
      conflicts: [
        {
          listing_id: "listing-inactive",
          code: "cart.listing_inactive",
          message_key: "cart.listing_inactive",
          details: {},
        },
      ],
    });
    expect(collectUnavailableListingIds({ cart, notices }).sort()).toEqual([
      "listing-inactive",
      "listing-oos",
    ]);
  });

  it("parses highlight query values", () => {
    expect([...parseHighlightListingIds("a,b ,c")]).toEqual(["a", "b", "c"]);
    expect(parseHighlightListingIds("").size).toBe(0);
  });

  it("builds a highlight query segment", () => {
    const built = buildCartUnavailableHighlightParam(["b", "a", "b"]);
    expect(decodeURIComponent(built.replace("highlight=", "")).split(",").sort()).toEqual([
      "a",
      "b",
    ]);
    expect(buildCartUnavailableHighlightParam([])).toBe("");
  });

  it("finds conflict-only listing ids", () => {
    const cart = baseCart({
      items: [],
      conflicts: [
        {
          listing_id: "ghost",
          code: "cart.listing_unavailable",
          message_key: "cart.listing_unavailable",
          details: {},
        },
      ],
    });
    expect(conflictListingIdsOnlyInConflicts(cart, ["ghost"])).toEqual(["ghost"]);
  });
});
