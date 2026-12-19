// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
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
    await waitFor(() => expect(document.activeElement?.textContent).toContain("Second item"));
  });

  it("falls back to the cart heading when removal unmounts the whole line", async () => {
    const user = userEvent.setup();

    function Harness() {
      const [shown, setShown] = useState(true);
      return (
        <div>
          <h1 data-testid="cart-page-header">
            <span id="cart-title">Cart</span>
          </h1>
          {shown ? (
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
                title_override: "Only item",
              }}
              onQtyChange={async () => {}}
              onRemove={async () => setShown(false)}
            />
          ) : null}
        </div>
      );
    }

    render(<Harness />);
    await user.click(screen.getByTestId("cart-remove-listing-1"));
    await waitFor(() =>
      expect(screen.queryByTestId("cart-line-listing-1")).not.toBeInTheDocument(),
    );
    await waitFor(() => expect(document.activeElement?.tagName).toBe("H1"));
  });
});
