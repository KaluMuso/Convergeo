// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";

import type { CheckoutShellLabels } from "./step-fulfilment";

const mocks = vi.hoisted(() => ({
  authEvent: (_event: string, _session: unknown) => {},
  verify: vi.fn(),
  fetch: vi.fn(),
}));
const browserAuthClient = vi.hoisted(() => ({
  onAuthStateChange: (fn: typeof mocks.authEvent) => {
    mocks.authEvent = fn;
    return { data: { subscription: { unsubscribe: vi.fn() } } };
  },
  getSession: () => Promise.resolve({ data: { session: null }, error: null }),
  signInWithOtp: () => Promise.resolve({ error: null }),
  verifyOtp: mocks.verify,
}));

vi.mock("@vergeo/auth/browser-client-lazy", () => ({
  getBrowserClient: () => Promise.resolve({ auth: browserAuthClient }),
}));
vi.mock("@vergeo/config", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@vergeo/config")>();
  return {
    ...actual,
    createApiClient: ({ getToken }: { getToken: () => string | undefined }) => ({
      request: async (path: string, init?: RequestInit) => {
        const headers = new Headers(init?.headers);
        const token = getToken();
        if (token) headers.set("Authorization", `Bearer ${token}`);
        const response = await fetch(`http://localhost${path}`, {
          ...init,
          headers,
        });
        const body = (await response.json()) as {
          error?: { code: string; message: string; request_id?: string };
        };
        if (!response.ok) {
          throw new actual.ApiError(
            body.error?.code ?? "fixture.error",
            body.error?.message ?? "Fixture error",
            { status: response.status },
          );
        }
        return body;
      },
    }),
  };
});
const router = { push: vi.fn(), replace: vi.fn(), refresh: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));
vi.mock("../../_components/cart/cart-store", () => ({
  useCartStore: () => ({
    cart: {
      cart_id: "fixture-cart",
      items: [{ id: "line-1" }],
      vendor_groups: [],
      subtotal_ngwee: 100,
      conflicts: [],
    },
    loading: false,
    loadError: false,
  }),
}));

const m = checkoutMessages.checkout;
const labels = {
  ...m,
  stepAnnouncementTemplate: m.stepAnnouncement,
  contact: {
    ...m.contact,
    otpDigitTemplate: m.contact.otpDigit,
    resendInTemplate: m.contact.resendIn,
    throttledTemplate: m.contact.throttled,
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
    qtyTemplate: m.review.qty,
    methodMomoTemplate: m.review.methodMomo,
    payerNumberTemplate: m.review.payerNumber,
    saleUnits: checkoutMessages.cart.saleUnits,
  },
  countdown: { ...m.countdown, ariaLiveTemplate: m.countdown.ariaLive },
} as unknown as CheckoutShellLabels;

const account = {
  access_token: "fixture-token",
  user: { id: "fixture-account", phone: "+260971234567" },
};

const checkoutSession = {
  session_id: "fixture-checkout",
  expires_at: new Date(Date.now() + 900_000).toISOString(),
  reservation_ttl_min: 15,
  contact_skipped: false,
  subtotal_ngwee: 10_000,
  vendor_groups: [
    {
      vendor_id: "fixture-vendor",
      vendor_name: "Fixture vendor",
      items: [
        {
          id: "line-1",
          listing_id: "listing-1",
          vendor_id: "fixture-vendor",
          qty: 1,
          unit_price_ngwee: 10_000,
          line_total_ngwee: 10_000,
          title_override: "Fixture item",
        },
      ],
      subtotal_ngwee: 10_000,
      delivery_eligible: false,
      delivery_offered: false,
      pickup_offered: true,
      pickup_location: null,
    },
  ],
};

const paymentOptions = {
  session_id: "fixture-checkout",
  subtotal_ngwee: 10_000,
  delivery_fee_ngwee: 0,
  total_ngwee: 10_000,
  cod_cap_ngwee: 50_000,
  cod_eligible: true,
  available_methods: ["cod"],
};

const fulfilmentTotals = {
  groups: [
    {
      vendor_id: "fixture-vendor",
      fulfilment: "pickup",
      delivery_zone: null,
      delivery_fee_ngwee: 0,
      subtotal_ngwee: 10_000,
    },
  ],
  landmark: null,
  addressId: null,
};

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });

type CheckoutShellComponent = typeof import("./step-fulfilment").CheckoutShell;
let CheckoutShell: CheckoutShellComponent;

async function expectStepTitleHasFocus(title: string) {
  const heading = await screen.findByRole("heading", { level: 2, name: title });
  await waitFor(() => expect(heading).toHaveFocus());
}

beforeEach(async () => {
  vi.resetModules();
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
  vi.stubGlobal("fetch", mocks.fetch);
  router.push.mockReset();
  router.replace.mockReset();
  mocks.fetch.mockReset();
  mocks.verify.mockReset();
  mocks.verify.mockImplementation(async () => {
    mocks.authEvent("SIGNED_IN", account);
    return { data: { session: account }, error: null };
  });
  mocks.fetch.mockImplementation(async (url: string) => {
    const path = new URL(url, "http://localhost").pathname;
    if (path.endsWith("/steps/contact")) return json({ verified: true, skipped: false });
    if (path.endsWith("/checkout/session")) return json(checkoutSession);
    if (path.endsWith("/steps/payment-options")) return json(paymentOptions);
    if (path.endsWith("/steps/fulfilment")) {
      return json({
        subtotal_ngwee: 10_000,
        delivery_fee_ngwee: 0,
        total_ngwee: 10_000,
        groups: fulfilmentTotals.groups,
      });
    }
    if (path.endsWith("/steps/payment")) return json(paymentOptions);
    if (path.endsWith("/orders")) {
      return json(
        {
          error: {
            code: "orders.fulfilment_not_confirmed",
            message: "Redo fulfilment",
          },
        },
        409,
      );
    }
    return json({});
  });
  await import("./step-fulfilment-step");
  await import("./step-payment");
  await import("./step-review");
  ({ CheckoutShell } = await import("./step-fulfilment"));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function editablePhoneField() {
  await waitFor(() => {
    const fields = screen.getAllByRole("textbox", { name: m.contact.nationalNumber });
    expect(fields.some((field) => !field.hasAttribute("readonly"))).toBe(true);
  });
  return screen
    .getAllByRole("textbox", { name: m.contact.nationalNumber })
    .find((field) => !field.hasAttribute("readonly"))!;
}

async function completeContact(user: ReturnType<typeof userEvent.setup>) {
  await user.type(await editablePhoneField(), "971234567");
  await user.click(screen.getByRole("button", { name: m.contact.sendOtp }));
  await user.click(screen.getByLabelText("Digit 1 of 6"));
  await user.keyboard("123456");
  await screen.findByText("Fixture vendor");
}

describe("checkout step heading focus", () => {
  it("does not move focus to a step title on first load", async () => {
    render(<CheckoutShell locale="en" labels={labels} />);
    await editablePhoneField();
    const contactTitle = screen.getByRole("heading", {
      level: 2,
      name: m.contact.title,
    });
    expect(contactTitle).not.toHaveFocus();
  });

  it("focuses the fulfilment title after Continue leaves contact", async () => {
    const user = userEvent.setup({ delay: null });
    render(<CheckoutShell locale="en" labels={labels} />);
    await completeContact(user);
    await expectStepTitleHasFocus(m.fulfilment.title);
  });

  it("focuses the payment title after fulfilment Continue", async () => {
    const user = userEvent.setup({ delay: null });
    render(<CheckoutShell locale="en" labels={labels} />);
    await completeContact(user);
    await expectStepTitleHasFocus(m.fulfilment.title);
    await user.click(screen.getByTestId("checkout-fulfilment-continue"));
    await expectStepTitleHasFocus(m.payment.title);
  });

  it("focuses the review title after payment Continue", async () => {
    const user = userEvent.setup({ delay: null });
    render(<CheckoutShell locale="en" labels={labels} />);
    await completeContact(user);
    await user.click(screen.getByTestId("checkout-fulfilment-continue"));
    const paymentContinue = await screen.findByTestId("checkout-payment-continue");
    await user.click(paymentContinue);
    await expectStepTitleHasFocus(m.review.title);
  });

  it("focuses the fulfilment title again when place order sends the buyer back", async () => {
    const user = userEvent.setup({ delay: null });
    render(<CheckoutShell locale="en" labels={labels} />);
    await completeContact(user);
    await user.click(screen.getByTestId("checkout-fulfilment-continue"));
    await user.click(await screen.findByTestId("checkout-payment-continue"));
    await screen.findByTestId("checkout-place-order");
    await user.click(screen.getByRole("checkbox", { name: m.review.consentLabel }));
    await user.click(screen.getByTestId("checkout-place-order"));
    await expectStepTitleHasFocus(m.fulfilment.title);
  });
});
