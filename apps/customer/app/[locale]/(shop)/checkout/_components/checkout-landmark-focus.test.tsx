// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";

import { StepFulfilment } from "./step-fulfilment-step";

import type { CheckoutSession, FulfilmentStepLabels } from "./step-fulfilment";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
}));

const catalogue = checkoutMessages.checkout.fulfilment;
const labels = {
  ...catalogue,
  area: undefined,
  loading: checkoutMessages.checkout.loading,
  error: checkoutMessages.checkout.error,
  zoneFee: (amount: string) => catalogue.zoneFee.replace("{amount}", amount),
  zoneLabel: (zone: string) => catalogue.zoneLabel.replace("{zone}", zone),
  pickupAt: (landmark: string) => catalogue.pickupAt.replace("{landmark}", landmark),
  pickupHours: (hours: string) => catalogue.pickupHours.replace("{hours}", hours),
  pilotOrderLimitTemplate: checkoutMessages.checkout.payment.pilotOrderLimit,
} as unknown as FulfilmentStepLabels;

const countdownLabels = {
  ...checkoutMessages.checkout.countdown,
  ariaLive: (time: string) => checkoutMessages.checkout.countdown.ariaLive.replace("{time}", time),
};

function buildSession(): CheckoutSession {
  return {
    session_id: "fixture-checkout",
    expires_at: new Date(Date.now() + 900_000).toISOString(),
    reservation_ttl_min: 15,
    contact_skipped: false,
    subtotal_ngwee: 10_000,
    vendor_groups: [
      {
        vendor_id: "v1",
        vendor_name: "Fixture shop",
        items: [
          {
            id: "line-1",
            listing_id: "listing-1",
            vendor_id: "v1",
            qty: 1,
            unit_price_ngwee: 10_000,
            line_total_ngwee: 10_000,
            title_override: "Fixture item",
          },
        ],
        subtotal_ngwee: 10_000,
        delivery_eligible: false,
        delivery_offered: true,
        pickup_offered: true,
        pickup_location: null,
      },
    ],
  };
}

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ areas: [] }), { status: 200 })),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("checkout landmark validation focus", () => {
  it("scrolls the landmark field into view and focuses it when Continue is pressed without a landmark", async () => {
    const scrollIntoView = vi.fn();
    const user = userEvent.setup();

    render(
      <StepFulfilment
        locale="en"
        session={buildSession()}
        accessToken="fixture-token"
        labels={labels}
        countdownLabels={countdownLabels}
        reservationExpiredMessage={checkoutMessages.checkout.reservationExpired}
        cartPath="/en/cart"
      />,
    );

    const landmarkField = screen.getByTestId("checkout-landmark-field");
    landmarkField.scrollIntoView = scrollIntoView;

    await user.click(screen.getByTestId("checkout-fulfilment-continue"));

    expect(await screen.findByText(catalogue.guide.landmarkRequired)).toBeVisible();
    await waitFor(() => {
      expect(scrollIntoView).toHaveBeenCalledWith({ block: "center", behavior: "auto" });
    });
    await waitFor(() => {
      expect(screen.getByLabelText(new RegExp(catalogue.landmarkLabel.slice(0, 12)))).toHaveFocus();
    });

    scrollIntoView.mockClear();
    await user.click(screen.getByTestId("checkout-fulfilment-continue"));

    await waitFor(() => {
      expect(scrollIntoView).toHaveBeenCalledWith({ block: "center", behavior: "auto" });
    });
    await waitFor(() => {
      expect(screen.getByLabelText(new RegExp(catalogue.landmarkLabel.slice(0, 12)))).toHaveFocus();
    });
  });
});
