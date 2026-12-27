// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BuyerTrustPanel } from "./buyer-trust-panel";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const deliveryLabels = {
  deliveryToday: "Leaves the shop today",
  deliveryTomorrow: "Leaves the shop tomorrow",
  deliveryDays: "Arrives in {min} to {max} days",
  pickupToday: "Ready today",
  pickupTomorrow: "Ready tomorrow",
  pickupDays: "Ready in {min} to {max} days",
};

const pillLabels = {
  delivery: "Lusaka delivery",
  pickup: "Pickup available",
};

describe("BuyerTrustPanel", () => {
  it("renders seller status, escrow, and returns link without inventing fulfillment", () => {
    render(
      <BuyerTrustPanel
        sellerStatusLabel="Preferred seller — Cairo Road Fashions"
        logisticsPillLabels={pillLabels}
        returnsLabel="Returns & refunds"
        returnsHref="/en/legal/returns"
        escrowLabel="When online payment is available, Convergeo holds your money until delivery."
      />,
    );

    expect(screen.getByTestId("pdp-trust-seller")).toHaveTextContent("Preferred seller");
    expect(screen.getByTestId("pdp-trust-escrow")).toHaveTextContent(
      "When online payment is available",
    );
    expect(screen.getByTestId("pdp-trust-returns")).toHaveAttribute("href", "/en/legal/returns");
    expect(screen.queryByTestId("pdp-trust-logistics")).not.toBeInTheDocument();
  });

  it("shows delivery/pickup pills only when fulfillment is available", () => {
    render(
      <BuyerTrustPanel
        sellerStatusLabel="Sold by Demo Vendor"
        deliveryAvailable
        pickupAvailable
        logisticsPillLabels={pillLabels}
        returnsLabel="Returns & refunds"
        returnsHref="/en/legal/returns"
        escrowLabel="Escrow wording"
      />,
    );

    expect(screen.getByTestId("pdp-trust-logistics")).toBeInTheDocument();
    expect(screen.getByText("Lusaka delivery")).toBeInTheDocument();
    expect(screen.getByText("Pickup available")).toBeInTheDocument();
  });

  it("shows the pilot return promise next to delivery when provided", () => {
    render(
      <BuyerTrustPanel
        sellerStatusLabel="Sold by Test"
        returnsLabel="Returns & refunds"
        returnsHref="/en/legal/returns"
        returnEligibilityLabel="Faulty or wrong item? Report it within 48 hours for a full refund."
        escrowLabel="Escrow"
      />,
    );
    expect(screen.getByTestId("pdp-trust-return-eligibility")).toHaveTextContent("48 hours");
  });

  it("works out the delivery line itself and never promises dispatch on Christmas Day", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-25T07:00:00Z")); // Friday 25 Dec, 09:00 Lusaka: a holiday
    render(
      <BuyerTrustPanel
        sellerStatusLabel="Seller"
        returnsLabel="Returns"
        returnsHref="/en/legal/returns"
        escrowLabel="Escrow"
        delivery={{
          input: {
            deliveryAvailable: true,
            pickupAvailable: false,
            fulfilmentMode: "stocked",
            inStock: true,
          },
          labels: deliveryLabels,
        }}
      />,
    );
    const line = screen.getByTestId("pdp-delivery-estimate");
    expect(line).toBeInTheDocument();
    expect(line).not.toHaveTextContent("today");
  });

  it("shows no delivery line without delivery input", () => {
    render(
      <BuyerTrustPanel
        sellerStatusLabel="Seller"
        returnsLabel="Returns"
        returnsHref="/en/legal/returns"
        escrowLabel="Escrow"
      />,
    );
    expect(screen.queryByTestId("pdp-delivery-estimate")).not.toBeInTheDocument();
  });
});
