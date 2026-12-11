// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";

import { CartLineItem } from "./line-items";

afterEach(() => {
  cleanup();
});

const labels = {
  decrease: "Decrease",
  increase: "Increase",
  value: "Qty {qty}",
  updating: "Updating",
  decreaseSymbol: "-",
  increaseSymbol: "+",
  unitPrice: "{amount} each",
  unitPriceMeasured: "{amount} per {quantity}",
  saleUnits: checkoutMessages.cart.saleUnits,
  madeToOrderLeadTime: "Made to order",
  lineTotal: "{amount}",
  quotedPriceBadge: "Quoted",
  remove: "Remove",
  removeLabel: "Remove {title}",
  saveForLater: "Save",
  saveForLaterLabel: "Save {title}",
  outOfStockLine: "Out of stock",
};

describe("CartLineItem focus on remove", () => {
  it("moves focus to the next line after removal", async () => {
    const user = userEvent.setup();
    const onRemove = vi.fn().mockResolvedValue(undefined);

    render(
      <div>
        <CartLineItem
          locale="en"
          labels={labels}
          item={{
            id: "line-1",
            listing_id: "listing-1",
            vendor_id: "vendor-a",
            qty: 1,
            unit_price_ngwee: 50_000,
            wholesale: false,
            line_total_ngwee: 50_000,
            title_override: "First item",
          }}
          onQtyChange={async () => {}}
          onRemove={onRemove}
        />
        <CartLineItem
          locale="en"
          labels={labels}
          item={{
            id: "line-2",
            listing_id: "listing-2",
            vendor_id: "vendor-a",
            qty: 1,
            unit_price_ngwee: 40_000,
            wholesale: false,
            line_total_ngwee: 40_000,
            title_override: "Second item",
          }}
          onQtyChange={async () => {}}
          onRemove={vi.fn().mockResolvedValue(undefined)}
        />
      </div>,
    );

    await user.click(screen.getByTestId("cart-remove-listing-1"));
    expect(onRemove).toHaveBeenCalledWith("listing-1");
    expect(document.activeElement?.textContent).toContain("Second item");
  });
});
