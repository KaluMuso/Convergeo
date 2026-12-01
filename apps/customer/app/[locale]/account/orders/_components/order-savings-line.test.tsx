import enOrders from "../../../../../../../packages/i18n/messages/en/orders.json";
// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { formatOrderSavingsAmount, OrderSavingsLine } from "./order-savings-line";

describe("OrderSavingsLine", () => {
  const amount = formatOrderSavingsAmount(2_500, "en");
  const line = enOrders.detail.youSaved.replace("{amount}", amount);

  it("renders nothing when discount is missing or zero", () => {
    const { container } = render(<OrderSavingsLine discountNgwee={0} children={line} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the localized savings copy for positive ngwee", () => {
    render(<OrderSavingsLine discountNgwee={2_500} children={line} />);
    expect(screen.getByTestId("order-savings-line")).toHaveTextContent(`You saved ${amount}`);
  });
});
