// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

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

type Offer = { delivery_offered?: boolean; pickup_offered?: boolean };

function group(vendorId: string, name: string, offer: Offer) {
  return {
    vendor_id: vendorId,
    vendor_name: name,
    items: [
      {
        id: `line-${vendorId}`,
        listing_id: `listing-${vendorId}`,
        vendor_id: vendorId,
        qty: 1,
        unit_price_ngwee: 7_500,
        line_total_ngwee: 7_500,
        title_override: "Item",
      },
    ],
    subtotal_ngwee: 7_500,
    delivery_eligible: false,
    pickup_location: null,
    ...offer,
  };
}

function buildSession(groups: ReturnType<typeof group>[]): CheckoutSession {
  return {
    session_id: "sess-1",
    expires_at: "2030-01-01T00:00:00Z",
    reservation_ttl_min: 15,
    subtotal_ngwee: 7_500 * groups.length,
    contact_skipped: false,
    vendor_groups: groups,
  } as unknown as CheckoutSession;
}

function renderFulfilment(session: CheckoutSession) {
  return render(
    <StepFulfilment
      locale="en"
      session={session}
      accessToken="token"
      labels={labels}
      countdownLabels={countdownLabels}
      reservationExpiredMessage={checkoutMessages.checkout.reservationExpired}
      cartPath="/en/cart"
      pilotMaxOrderNgwee={null}
    />,
  );
}

afterEach(() => {
  cleanup();
});

/** Before the server has priced the order, K0.00 would read as "free delivery". */
describe("delivery fees line before the fee is known", () => {
  it("says the fee is worked out next while delivery is chosen", () => {
    renderFulfilment(buildSession([group("v1", "Shop One", {})]));
    expect(screen.getByTestId("delivery-fees-value")).toHaveTextContent(
      checkoutMessages.checkout.fulfilment.deliveryFeesPending,
    );
    expect(screen.getByTestId("delivery-fees-value")).not.toHaveTextContent("K0.00");
  });

  it("shows K0.00 when every shop is collect-only, because nothing is charged", () => {
    renderFulfilment(buildSession([group("v1", "Shop One", { delivery_offered: false })]));
    expect(screen.getByTestId("delivery-fees-value")).toHaveTextContent("K0.00");
  });
});
