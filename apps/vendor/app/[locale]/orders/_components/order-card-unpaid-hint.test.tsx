// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it } from "vitest";

import vendorMessages from "../../../../../../packages/i18n/messages/en/vendor.json";

import { OrderNextStepHint } from "./order-guidance";

afterEach(() => {
  cleanup();
});

function wrap(order: Parameters<typeof OrderNextStepHint>[0]["order"]) {
  return render(
    <NextIntlClientProvider
      locale="en"
      messages={{ vendor: vendorMessages }}
      timeZone="Africa/Lusaka"
    >
      <OrderNextStepHint order={order} />
    </NextIntlClientProvider>,
  );
}

describe("order list unpaid hint", () => {
  it("shows waiting for payment on an unpaid placed Mobile Money order", () => {
    wrap({ status: "placed", fulfilment: "delivery", available_actions: [] });
    expect(screen.getByTestId("vendor-order-next-hint")).toHaveTextContent(
      "Waiting for the buyer to pay",
    );
  });

  it("shows accept or reject when confirm is available", () => {
    wrap({
      status: "placed",
      fulfilment: "delivery",
      available_actions: ["confirm", "reject"],
    });
    expect(screen.getByTestId("vendor-order-next-hint")).toHaveTextContent(
      "Next: accept or reject",
    );
  });

  it("shows accept or reject for a cash order awaiting shop decision", () => {
    wrap({ status: "placed", fulfilment: "pickup", available_actions: ["confirm"] });
    expect(screen.getByTestId("vendor-order-next-hint")).toHaveTextContent(
      "Next: accept or reject",
    );
  });

  it("keeps accept or reject when available_actions is omitted", () => {
    wrap({ status: "placed", fulfilment: "delivery" });
    expect(screen.getByTestId("vendor-order-next-hint")).toHaveTextContent(
      "Next: accept or reject",
    );
  });
});
