// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";

import type { CheckoutShellLabels } from "./step-fulfilment";

const sessionState = vi.hoisted(() => ({
  session: {
    access_token: "signed-in-token",
    user: { id: "buyer-1", phone: "+260971234567" },
  },
  loading: false,
  generation: 1,
  error: null,
}));

const { contactRequest } = vi.hoisted(() => ({
  contactRequest: vi.fn(),
}));

const cartState = vi.hoisted(() => ({ loading: false }));

vi.mock("@vergeo/auth/browser-client-lazy", () => ({
  getBrowserClient: () =>
    Promise.resolve({
      auth: {
        onAuthStateChange: () => ({ data: { subscription: { unsubscribe: vi.fn() } } }),
        getSession: () => Promise.resolve({ data: { session: null }, error: null }),
      },
    }),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
}));

vi.mock("../../_components/cart/cart-store", () => ({
  useCartStore: () => ({
    cart: {
      cart_id: "fixture-cart",
      items: [{ id: "line-1" }],
      vendor_groups: [],
      subtotal_ngwee: 100,
      conflicts: [],
    },
    loading: cartState.loading,
    loadError: false,
  }),
}));

vi.mock("../../../../../lib/customer-session", () => ({
  customerAuth: { snapshot: () => ({ ...sessionState }) },
  getReadyCustomerSession: async () => sessionState.session,
  useSession: () => ({ ...sessionState }),
}));

vi.mock("@vergeo/config", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@vergeo/config")>();
  return {
    ...actual,
    createApiClient: () => ({ request: contactRequest }),
  };
});

const m = checkoutMessages.checkout;
const labels = {
  ...m,
  stepAnnouncementTemplate: m.stepAnnouncement,
  contact: {
    ...m.contact,
    otpDigitTemplate: m.contact.otpDigit,
    resendInTemplate: m.contact.resendIn,
    throttledTemplate: m.contact.throttled,
    phoneMismatch: m.contact.phoneMismatch,
  },
  fulfilment: {
    ...m.fulfilment,
    zoneFeeTemplate: m.fulfilment.zoneFee,
    zoneLabelTemplate: m.fulfilment.zoneLabel,
    pickupAtTemplate: m.fulfilment.pickupAt,
    pickupHoursTemplate: m.fulfilment.pickupHours,
  },
  payment: { ...m.payment, codIneligibleTemplate: m.payment.codIneligible },
  review: {
    ...m.review,
    methodMomoTemplate: m.review.methodMomo,
    payerNumberTemplate: m.review.payerNumber,
  },
  countdown: { ...m.countdown, ariaLiveTemplate: m.countdown.ariaLive },
} as unknown as CheckoutShellLabels;

afterEach(() => {
  cleanup();
  cartState.loading = false;
  contactRequest.mockReset();
});

describe("checkout contact step 422 (#1372)", () => {
  it("shows a phone-field error when auto contact POST returns 422 for an unverified account number", async () => {
    const { ApiError } = await import("@vergeo/config");
    contactRequest.mockRejectedValue(
      new ApiError("checkout.phone_required", "A verified phone number is required for checkout", {
        status: 422,
        details: { field: "phone", unverified_allowed: true },
      }),
    );
    const { CheckoutShell } = await import("./step-fulfilment");
    render(<CheckoutShell locale="en" labels={labels} />);

    await screen.findByTestId("checkout-contact-add-phone");
    const field = screen.getByLabelText(m.contact.nationalNumber);
    expect(field).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("alert")).toHaveTextContent(m.contact.needContactPhone);
    expect(screen.queryByText(m.error)).not.toBeInTheDocument();
  });

  it("moves focus to the phone field and clears the error when the buyer edits it", async () => {
    const { ApiError } = await import("@vergeo/config");
    contactRequest.mockRejectedValue(
      new ApiError("checkout.phone_required", "A verified phone number is required for checkout", {
        status: 422,
        details: { field: "phone", unverified_allowed: true },
      }),
    );
    const { CheckoutShell } = await import("./step-fulfilment");
    render(<CheckoutShell locale="en" labels={labels} />);

    await screen.findByTestId("checkout-contact-add-phone");
    const field = screen.getByLabelText(m.contact.nationalNumber);
    // The shell focuses the step heading in a layout effect and the phone field takes
    // focus from a later passive effect (#1950), so the field is in the DOM a beat
    // before it has focus. Wait for the final state; it must still end on the field.
    await waitFor(() => expect(field).toHaveFocus());
    expect(field).toHaveAttribute("aria-describedby");
    fireEvent.change(field, { target: { value: "971234567" } });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(field).not.toHaveAttribute("aria-invalid", "true");
  });

  it("keeps focus on the phone field when the cart finishes refreshing after the error (#1950)", async () => {
    const { ApiError } = await import("@vergeo/config");
    contactRequest.mockRejectedValue(
      new ApiError("checkout.phone_required", "A verified phone number is required for checkout", {
        status: 422,
        details: { field: "phone", unverified_allowed: true },
      }),
    );
    const { CheckoutShell } = await import("./step-fulfilment");
    const { rerender } = render(<CheckoutShell locale="en" labels={labels} />);

    await screen.findByTestId("checkout-contact-add-phone");
    const field = screen.getByLabelText(m.contact.nationalNumber);
    await waitFor(() => expect(field).toHaveFocus());

    // A cart refresh after the error flips the shell's busy flag. The step has not
    // changed, so focus must stay on the phone field, not jump to the step heading.
    cartState.loading = true;
    rerender(<CheckoutShell locale="en" labels={labels} />);
    cartState.loading = false;
    rerender(<CheckoutShell locale="en" labels={labels} />);

    await waitFor(() => expect(screen.getByLabelText(m.contact.nationalNumber)).toHaveFocus());
  });
});
