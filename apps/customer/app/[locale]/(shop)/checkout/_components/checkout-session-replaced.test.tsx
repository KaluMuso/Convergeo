// @vitest-environment jsdom
/**
 * Starting a checkout abandons the buyer's other pending checkouts. The old one
 * still shows a running timer, then fails with "reservation expired". With time
 * left on the timer that is a replaced session, not a timeout: checkout must
 * start afresh here instead of sending the buyer to the cart.
 */
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import enMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";

import type { CheckoutShellLabels } from "./step-fulfilment";

const state = vi.hoisted(() => ({
  session: {
    access_token: "token",
    user: { id: "buyer", phone: "+260971000001" },
  },
  loading: false,
  generation: 1,
  error: null,
}));
const calls = vi.hoisted(() => ({
  sessions: 0,
  expiresInMs: 900_000,
  push: vi.fn(),
}));

vi.mock("../../../../../lib/customer-session", () => ({
  useSession: () => ({ ...state }),
  customerAuth: { snapshot: () => ({ ...state }) },
  getReadyCustomerSession: async () => state.session,
}));
vi.mock("@vergeo/config", () => ({
  ApiError: class ApiError extends Error {
    code = "checkout.reservation_expired";
    details: Record<string, unknown> = {};
  },
  createApiClient: () => ({
    request: async (path: string) => {
      if (path === "/checkout/steps/contact") return { verified: true };
      if (path === "/checkout/session") {
        calls.sessions += 1;
        return {
          session_id: `session-${calls.sessions}`,
          expires_at: new Date(Date.now() + calls.expiresInMs).toISOString(),
          reservation_ttl_min: 15,
          subtotal_ngwee: 15_000,
          contact_skipped: true,
          vendor_groups: [
            {
              vendor_id: "v1",
              vendor_name: "Kalingalinga Fabrics",
              items: [],
              subtotal_ngwee: 15_000,
              delivery_eligible: false,
              // A pickup-only shop: this test is about the session, not an address.
              delivery_offered: false,
              pickup_location: null,
            },
          ],
        };
      }
      if (path.startsWith("/checkout/steps/payment-options")) {
        return {
          session_id: "x",
          subtotal_ngwee: 15_000,
          delivery_fee_ngwee: 0,
          total_ngwee: 15_000,
          cod_cap_ngwee: 50_000,
          cod_eligible: true,
          available_methods: ["momo", "card", "cod"],
        };
      }
      if (path === "/checkout/steps/fulfilment") {
        const { ApiError } = await import("@vergeo/config");
        throw new (ApiError as unknown as new () => Error)();
      }
      throw new Error(`unexpected ${path}`);
    },
  }),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: calls.push, replace: vi.fn(), refresh: vi.fn() }),
}));

const { CheckoutShell } = await import("./step-fulfilment");

function labelsFor(catalogue: typeof enMessages): CheckoutShellLabels {
  const m = catalogue.checkout;
  return {
    pageTitle: m.pageTitle,
    stepAnnouncementTemplate: m.stepAnnouncement,
    doneIndicator: m.doneIndicator,
    steps: m.steps,
    contact: m.contact,
    fulfilment: m.fulfilment,
    payment: m.payment,
    review: m.review,
    countdown: { ...m.countdown, ariaLiveTemplate: m.countdown.ariaLive },
    reservationExpired: m.reservationExpired,
    loading: m.loading,
    error: m.error,
    emptyCart: m.emptyCart,
    continueShopping: enMessages.cart.browseCta,
    returnsCta: enMessages.cart.emptyReturnsCta,
    backToCart: enMessages.checkout.backToCart,
    overCodCapTemplate: m.overCodCap,
  } as unknown as CheckoutShellLabels;
}

afterEach(() => {
  cleanup();
  calls.sessions = 0;
  calls.expiresInMs = 900_000;
  calls.push.mockReset();
});

describe("checkout session replaced while its timer still shows time left", () => {
  it("starts a fresh checkout instead of sending the buyer to the cart", async () => {
    render(<CheckoutShell locale="en" labels={labelsFor(enMessages)} />);
    await screen.findByText("Kalingalinga Fabrics");
    expect(calls.sessions).toBe(1);

    fireEvent.click(screen.getByRole("button", { name: enMessages.checkout.fulfilment.continue }));

    await waitFor(() => expect(calls.sessions).toBe(2));
    expect(calls.push).not.toHaveBeenCalledWith(
      expect.stringContaining("notice=reservation_expired"),
    );
  });

  it("still sends the buyer to the cart when the time really ran out", async () => {
    calls.expiresInMs = 5_000;
    render(<CheckoutShell locale="en" labels={labelsFor(enMessages)} />);
    await screen.findByText("Kalingalinga Fabrics");

    fireEvent.click(screen.getByRole("button", { name: enMessages.checkout.fulfilment.continue }));

    await waitFor(() =>
      expect(calls.push).toHaveBeenCalledWith("/en/cart?notice=reservation_expired"),
    );
    expect(calls.sessions).toBe(1);
  });

  it("recovers only once, so a session that keeps failing cannot loop", async () => {
    render(<CheckoutShell locale="en" labels={labelsFor(enMessages)} />);
    await screen.findByText("Kalingalinga Fabrics");
    fireEvent.click(screen.getByRole("button", { name: enMessages.checkout.fulfilment.continue }));
    await waitFor(() => expect(calls.sessions).toBe(2));
    await screen.findByText("Kalingalinga Fabrics");
    fireEvent.click(screen.getByRole("button", { name: enMessages.checkout.fulfilment.continue }));
    await waitFor(() =>
      expect(calls.push).toHaveBeenCalledWith("/en/cart?notice=reservation_expired"),
    );
    expect(calls.sessions).toBe(2);
  });
});

describe("screen-reader announcement of the reservation timeout", () => {
  it("says nothing about time running out while the timer is still running", async () => {
    render(<CheckoutShell locale="en" labels={labelsFor(enMessages)} />);
    await screen.findByText("Kalingalinga Fabrics");
    expect(screen.queryByText(enMessages.checkout.reservationExpired)).toBeNull();
    const live = document.querySelector('[aria-live="assertive"]');
    expect(live).not.toBeNull();
    expect(live).toHaveTextContent("");
  });

  it("announces it once the time has actually run out", async () => {
    calls.expiresInMs = 1_500;
    render(<CheckoutShell locale="en" labels={labelsFor(enMessages)} />);
    await screen.findByText("Kalingalinga Fabrics");
    expect(
      await screen.findByText(enMessages.checkout.reservationExpired, {}, { timeout: 4_000 }),
    ).toBeInTheDocument();
  });
});
