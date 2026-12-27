// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { OrdersSubnav } from "./orders-subnav";

const labels = { aria: "Order lists", all: "All orders", toPay: "To pay" };

afterEach(cleanup);

describe("OrdersSubnav", () => {
  it("shows nothing while no checkout waits for payment", () => {
    const { container } = render(
      <OrdersSubnav locale="en" active="all" awaitingCount={0} labels={labels} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("links to the To pay list with the number waiting", () => {
    render(<OrdersSubnav locale="en" active="all" awaitingCount={2} labels={labels} />);
    expect(screen.getByTestId("orders-tab-to-pay")).toHaveAttribute(
      "href",
      "/en/account/orders/to-pay",
    );
    expect(screen.getByTestId("orders-tab-to-pay-badge")).toHaveTextContent("2");
    expect(screen.getByTestId("orders-tab-all")).toHaveAttribute("aria-current", "page");
  });
});
