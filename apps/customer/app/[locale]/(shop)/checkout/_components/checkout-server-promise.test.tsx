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
const guide = {
  ...catalogue.guide,
  promiseTodayTemplate: catalogue.guide.promiseToday,
  promiseTomorrowTemplate: catalogue.guide.promiseTomorrow,
  promiseLaterTemplate: catalogue.guide.promiseLater,
};
const labels = {
  ...catalogue,
  guide,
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

const session = {
  session_id: "sess-1",
  expires_at: "2030-01-01T00:00:00Z",
  reservation_ttl_min: 15,
  subtotal_ngwee: 40_000,
  contact_skipped: false,
  vendor_groups: [
    {
      vendor_id: "v1",
      vendor_name: "Shop",
      items: [
        {
          id: "line-1",
          listing_id: "listing-1",
          vendor_id: "v1",
          qty: 1,
          unit_price_ngwee: 40_000,
          line_total_ngwee: 40_000,
          title_override: "Item",
        },
      ],
      subtotal_ngwee: 40_000,
      delivery_eligible: true,
      pickup_location: null,
    },
  ],
} as unknown as CheckoutSession;

// Wednesday 11 Nov 2026, 09:00 in Lusaka.
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-11-11T07:00:00Z"));
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      const json = (data: unknown) =>
        new Response(JSON.stringify(data), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      if (url.includes("/account/addresses")) return json({ id: "addr-1" });
      if (url.includes("/checkout/steps/fulfilment")) {
        // An older API still answers with a same-day window.
        return json({
          subtotal_ngwee: 40_000,
          delivery_fee_ngwee: 6_000,
          total_ngwee: 46_000,
          groups: [],
          delivery_promise: {
            day: "today",
            date: "2026-11-11",
            window_start: "12:00",
            window_end: "14:30",
          },
        });
      }
      return json({});
    }),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("a same-day promise from an older API never shows next to the next-day sentence", () => {
  it("keeps the next working day when the pilot cap keeps the card open after Continue", async () => {
    const user = userEvent.setup({ advanceTimers: () => undefined });
    render(
      <StepFulfilment
        locale="en"
        session={session}
        accessToken="token"
        labels={labels}
        countdownLabels={countdownLabels}
        reservationExpiredMessage={checkoutMessages.checkout.reservationExpired}
        cartPath="/en/cart"
        // Items fit, but items plus the delivery fee go over the cap, so the card stays open.
        pilotMaxOrderNgwee={45_000}
      />,
    );
    expect(screen.getByTestId("checkout-promise")).toHaveTextContent("Delivery tomorrow");

    await user.type(
      screen.getByLabelText(new RegExp(catalogue.landmarkLabel.slice(0, 12))),
      "Woodlands Stage 2",
    );
    await user.click(screen.getByTestId("checkout-fulfilment-continue"));

    await waitFor(() => {
      expect(screen.getByTestId("checkout-fulfilment-continue")).toBeDisabled();
    });
    expect(screen.getByTestId("checkout-promise")).toHaveTextContent("Delivery tomorrow");
    expect(screen.getByTestId("checkout-promise")).not.toHaveTextContent(/today/i);
  });
});
