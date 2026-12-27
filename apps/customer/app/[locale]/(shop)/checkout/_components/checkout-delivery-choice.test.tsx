// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";

import { StepFulfilment, defaultFulfilment } from "./step-fulfilment-step";

import type { CheckoutSession, FulfilmentStepLabels } from "./step-fulfilment";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
}));

/**
 * `delivery_eligible` is the retired free-delivery flag: the API sends false for every
 * group, so it must never decide whether a buyer may choose delivery. Only what the shop
 * offers (`delivery_offered`, `pickup_offered`) decides.
 */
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

const sent: { url: string; body: unknown }[] = [];

beforeEach(() => {
  sent.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      sent.push({ url, body: init?.body ? JSON.parse(String(init.body)) : null });
      const json = (data: unknown) =>
        new Response(JSON.stringify(data), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      if (url.includes("/account/addresses")) return json({ id: "addr-1" });
      if (url.includes("/checkout/steps/fulfilment")) {
        return json({
          subtotal_ngwee: 22_500,
          delivery_fee_ngwee: 6_000,
          total_ngwee: 28_500,
          groups: [],
        });
      }
      return json({});
    }),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const deliveryRadio = (index = 0) => screen.getAllByLabelText(labels.delivery)[index]!;
const pickupRadio = (index = 0) => screen.getAllByLabelText(labels.pickup)[index]!;

describe("defaultFulfilment ignores the retired free-delivery flag", () => {
  it("chooses delivery whenever the shop offers it, eligible flag or not", () => {
    expect(defaultFulfilment({ delivery_eligible: false })).toBe("delivery");
    expect(defaultFulfilment({ delivery_eligible: true })).toBe("delivery");
    expect(defaultFulfilment({})).toBe("delivery");
  });

  it("falls back to pickup only when delivery is not offered", () => {
    expect(defaultFulfilment({ delivery_eligible: true, delivery_offered: false })).toBe("pickup");
    expect(defaultFulfilment({ delivery_eligible: false, delivery_offered: false })).toBe("pickup");
  });
});

describe("checkout lets the buyer choose delivery", () => {
  it("delivery and pickup offered: delivery is enabled and chosen, pickup stays available", async () => {
    const user = userEvent.setup();
    renderFulfilment(buildSession([group("v1", "Shop", {})]));

    expect(deliveryRadio()).toBeEnabled();
    expect(deliveryRadio()).toBeChecked();
    expect(pickupRadio()).toBeEnabled();
    // Delivery needs a place: the landmark box shows and the outside-zone note does not.
    expect(screen.getByLabelText(new RegExp(catalogue.landmarkLabel.slice(0, 12)))).toBeVisible();
    expect(screen.queryByText(catalogue.outsideZone)).toBeNull();

    await user.click(pickupRadio());
    expect(pickupRadio()).toBeChecked();
    expect(screen.queryByLabelText(new RegExp(catalogue.landmarkLabel.slice(0, 12)))).toBeNull();

    await user.click(deliveryRadio());
    expect(deliveryRadio()).toBeChecked();
    expect(screen.getByLabelText(new RegExp(catalogue.landmarkLabel.slice(0, 12)))).toBeVisible();
  });

  it("a buyer who skips the choice and presses Continue is asked for a landmark, no order is sent", async () => {
    const user = userEvent.setup();
    renderFulfilment(buildSession([group("v1", "Shop", {})]));

    await user.click(screen.getByTestId("checkout-fulfilment-continue"));

    expect(await screen.findByText(catalogue.guide.landmarkRequired)).toBeVisible();
    expect(sent.filter((call) => call.url.includes("/checkout/"))).toHaveLength(0);
    expect(sent.filter((call) => call.url.includes("/account/addresses"))).toHaveLength(0);
  });

  it("delivery only: chosen and enabled, pickup unavailable", () => {
    renderFulfilment(buildSession([group("v1", "Shop", { pickup_offered: false })]));
    expect(deliveryRadio()).toBeEnabled();
    expect(deliveryRadio()).toBeChecked();
    expect(pickupRadio()).toBeDisabled();
  });

  it("pickup only: pickup chosen, delivery unavailable, no landmark box", () => {
    renderFulfilment(buildSession([group("v1", "Shop", { delivery_offered: false })]));
    expect(deliveryRadio()).toBeDisabled();
    expect(pickupRadio()).toBeEnabled();
    expect(pickupRadio()).toBeChecked();
    expect(screen.queryByLabelText(new RegExp(catalogue.landmarkLabel.slice(0, 12)))).toBeNull();
  });

  it("mixed shops: each shop gets its own route, and the order sends exactly those", async () => {
    const user = userEvent.setup();
    renderFulfilment(
      buildSession([
        group("v1", "Both", {}),
        group("v2", "Pickup shop", { delivery_offered: false }),
        group("v3", "Delivery shop", { pickup_offered: false }),
      ]),
    );

    expect(deliveryRadio(0)).toBeChecked();
    expect(deliveryRadio(1)).toBeDisabled();
    expect(pickupRadio(1)).toBeChecked();
    expect(deliveryRadio(2)).toBeChecked();
    expect(pickupRadio(2)).toBeDisabled();

    await user.type(
      screen.getByLabelText(new RegExp(catalogue.landmarkLabel.slice(0, 12))),
      "Woodlands Stage 2",
    );
    await user.click(screen.getByTestId("checkout-fulfilment-continue"));

    await waitFor(() => {
      expect(sent.some((call) => call.url.includes("/checkout/steps/fulfilment"))).toBe(true);
    });
    const request = sent.find((call) => call.url.includes("/checkout/steps/fulfilment"))!;
    expect(request.body).toMatchObject({
      session_id: "sess-1",
      address: { landmark: "Woodlands Stage 2", address_type: "home" },
      groups: [
        { vendor_id: "v1", fulfilment: "delivery" },
        { vendor_id: "v2", fulfilment: "pickup" },
        { vendor_id: "v3", fulfilment: "delivery" },
      ],
    });
    // The delivery fee shown is the one the API priced for that area, not a client guess.
    await waitFor(() => {
      expect(screen.getByText("K60.00")).toBeInTheDocument();
    });
  });
});
