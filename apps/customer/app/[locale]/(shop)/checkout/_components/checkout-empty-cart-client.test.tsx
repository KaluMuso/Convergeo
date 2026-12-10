// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";

import type { CheckoutShellLabels } from "./step-fulfilment";

vi.mock("../../../../../lib/customer-session", () => ({
  useSession: () => ({ session: null, loading: false }),
  getReadyCustomerSession: vi.fn(),
  customerAuth: {
    snapshot: () => ({ session: null, loading: false, error: null, generation: 0 }),
    subscribe: () => () => undefined,
  },
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
}));
vi.mock("../../_components/cart/cart-store", () => ({
  useCartStore: () => ({
    cart: { cart_id: "c", items: [], vendor_groups: [], subtotal_ngwee: 0, conflicts: [] },
    loading: false,
    loadError: false,
  }),
}));

const { CheckoutShell } = await import("./step-fulfilment");

const m = checkoutMessages.checkout;
const labels = {
  pageTitle: m.pageTitle,
  stepAnnouncementTemplate: m.stepAnnouncement,
  doneIndicator: m.doneIndicator,
  steps: m.steps,
  contact: m.contact,
  fulfilment: m.fulfilment,
  payment: m.payment,
  review: m.review,
  countdown: m.countdown,
  reservationExpired: m.reservationExpired,
  loading: m.loading,
  error: m.error,
  emptyCart: m.emptyCart,
  continueShopping: checkoutMessages.cart.browseCta,
  returnsCta: checkoutMessages.cart.emptyReturnsCta,
} as unknown as CheckoutShellLabels;

afterEach(cleanup);

describe("checkout client-side empty-cart fallback", () => {
  it("mirrors the server empty state with shopping and returns links", () => {
    render(<CheckoutShell locale="en" labels={labels} />);
    expect(screen.getByTestId("checkout-empty-cart")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: checkoutMessages.cart.browseCta })).toHaveAttribute(
      "href",
      "/en",
    );
    expect(screen.getByTestId("checkout-empty-returns-link")).toHaveAttribute(
      "href",
      "/en/account/orders?from=returns",
    );
  });
});
