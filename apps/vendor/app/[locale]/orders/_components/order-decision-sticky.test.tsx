// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import vendorMessages from "../../../../../../packages/i18n/messages/en/vendor.json";

import { OrderActionBar } from "./action-bar";

const ORDER_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function wrap(node: React.ReactNode) {
  return render(
    <NextIntlClientProvider
      locale="en"
      messages={{ vendor: vendorMessages, common: { "common.retry": "Retry" } }}
      timeZone="Africa/Lusaka"
    >
      {node}
    </NextIntlClientProvider>,
  );
}

describe("OrderActionBar mobile decision sticky", () => {
  it("pins accept and reject above the bottom nav on small screens", async () => {
    wrap(
      <OrderActionBar
        orderId={ORDER_ID}
        availableActions={["confirm", "reject"]}
        onActionComplete={vi.fn()}
        onError={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("vendor-order-decision-sticky")).toBeInTheDocument();
    });
    const sticky = screen.getByTestId("vendor-order-decision-sticky");
    expect(sticky.className).toContain("lg:hidden");
    expect(sticky.style.bottom).toMatch(/calc/);
    expect(within(sticky).getByTestId("vendor-order-action-confirm")).toBeInTheDocument();
    expect(within(sticky).getByTestId("vendor-order-action-reject")).toBeInTheDocument();
  });

  it("does not render a decision sticky bar when only fulfilment actions remain", () => {
    wrap(
      <OrderActionBar
        orderId={ORDER_ID}
        availableActions={["pack", "ship"]}
        onActionComplete={vi.fn()}
        onError={vi.fn()}
      />,
    );
    expect(screen.queryByTestId("vendor-order-decision-sticky")).not.toBeInTheDocument();
  });
});
