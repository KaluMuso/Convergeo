// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";

import { StepFulfilment } from "./step-fulfilment-step";
import { StepPayment } from "./step-payment";
import { StepReview } from "./step-review";

import type { CheckoutSession, FulfilmentStepLabels } from "./step-fulfilment";
import type { PaymentOptions } from "./step-payment";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
}));

const session = {
  session_id: "sess-1",
  expires_at: new Date(Date.now() + 600_000).toISOString(),
  reservation_ttl_min: 15,
  subtotal_ngwee: 98_000,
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
          unit_price_ngwee: 98_000,
          line_total_ngwee: 98_000,
          title_override: "Item",
        },
      ],
      subtotal_ngwee: 98_000,
      delivery_eligible: true,
      pickup_location: null,
    },
  ],
} satisfies CheckoutSession;

const totalsOverCap: PaymentOptions = {
  session_id: "sess-1",
  subtotal_ngwee: 98_000,
  delivery_fee_ngwee: 5_000,
  total_ngwee: 103_000,
  cod_cap_ngwee: 50_000,
  cod_eligible: false,
};

const totalsAtCap: PaymentOptions = {
  ...totalsOverCap,
  total_ngwee: 100_000,
  delivery_fee_ngwee: 2_000,
  subtotal_ngwee: 98_000,
};

const reviewLabels = {
  title: checkoutMessages.checkout.review.title,
  subtitle: checkoutMessages.checkout.review.subtitle,
  lineItems: checkoutMessages.checkout.review.lineItems,
  qtyTemplate: checkoutMessages.checkout.review.qty,
  subtotal: checkoutMessages.checkout.review.subtotal,
  deliveryFees: checkoutMessages.checkout.review.deliveryFees,
  total: checkoutMessages.checkout.review.total,
  paymentMethod: checkoutMessages.checkout.review.paymentMethod,
  methodMomo: checkoutMessages.checkout.review.methodMomo,
  methodCard: checkoutMessages.checkout.review.methodCard,
  methodCod: checkoutMessages.checkout.review.methodCod,
  railMtn: checkoutMessages.checkout.review.railMtn,
  railAirtel: checkoutMessages.checkout.review.railAirtel,
  payerNumber: checkoutMessages.checkout.review.payerNumber,
  escrowTitle: checkoutMessages.checkout.review.escrowTitle,
  escrowStep1: checkoutMessages.checkout.review.escrowStep1,
  escrowStep2: checkoutMessages.checkout.review.escrowStep2,
  escrowStep3: checkoutMessages.checkout.review.escrowStep3,
  consentLabel: checkoutMessages.checkout.review.consentLabel,
  consentRequired: checkoutMessages.checkout.review.consentRequired,
  placeOrder: checkoutMessages.checkout.review.placeOrder,
  loading: checkoutMessages.checkout.review.loading,
  placingOrder: checkoutMessages.checkout.review.placingOrder,
  placeOrderUnavailable: checkoutMessages.checkout.review.placeOrderUnavailable,
  whatHappensNext: checkoutMessages.checkout.review.whatHappensNext,
  nextMomo: checkoutMessages.checkout.review.nextMomo,
  nextCard: checkoutMessages.checkout.review.nextCard,
  nextCod: checkoutMessages.checkout.review.nextCod,
  saleUnits: checkoutMessages.cart.saleUnits,
  madeToOrderLeadTime: checkoutMessages.cart.madeToOrderLeadTime,
  pilotOrderLimitTemplate: checkoutMessages.checkout.payment.pilotOrderLimit,
};

function renderReview(
  totals: PaymentOptions,
  pilotMaxOrderNgwee: number | null,
  onPlaceOrder = vi.fn(),
) {
  const checkoutNamespaceMessages = {
    cart: checkoutMessages.cart,
    ...checkoutMessages.checkout,
  };
  return render(
    <NextIntlClientProvider locale="en" messages={{ checkout: checkoutNamespaceMessages }}>
      <StepReview
        locale="en"
        session={session}
        totals={totals}
        payment={{ method: "momo", rail: "mtn", payer_number: "+260971000001" }}
        labels={reviewLabels}
        fulfilment={{ groups: [], landmark: null }}
        pilotMaxOrderNgwee={pilotMaxOrderNgwee}
        onPlaceOrder={onPlaceOrder}
      />
    </NextIntlClientProvider>,
  );
}

afterEach(() => {
  cleanup();
});

const fulfilmentCatalogue = checkoutMessages.checkout.fulfilment;
const fulfilmentLabels = {
  ...fulfilmentCatalogue,
  area: undefined,
  loading: checkoutMessages.checkout.loading,
  error: checkoutMessages.checkout.error,
  zoneFee: (amount: string) => fulfilmentCatalogue.zoneFee.replace("{amount}", amount),
  zoneLabel: (zone: string) => fulfilmentCatalogue.zoneLabel.replace("{zone}", zone),
  pickupAt: (landmark: string) => fulfilmentCatalogue.pickupAt.replace("{landmark}", landmark),
  pickupHours: (hours: string) => fulfilmentCatalogue.pickupHours.replace("{hours}", hours),
  pilotOrderLimitTemplate: checkoutMessages.checkout.payment.pilotOrderLimit,
} satisfies FulfilmentStepLabels;

const countdownLabels = {
  ...checkoutMessages.checkout.countdown,
  ariaLive: (time: string) => checkoutMessages.checkout.countdown.ariaLive.replace("{time}", time),
};

const baseGroup = session.vendor_groups[0]!;
const baseLine = baseGroup.items[0]!;

const pickupOnlySession: CheckoutSession = {
  ...session,
  subtotal_ngwee: 103_000,
  vendor_groups: [
    {
      ...baseGroup,
      subtotal_ngwee: 103_000,
      delivery_eligible: false,
      pickup_location: null,
      items: [
        {
          ...baseLine,
          unit_price_ngwee: 103_000,
          line_total_ngwee: 103_000,
        },
      ],
    },
  ],
};

const paymentLabels = {
  ...checkoutMessages.checkout.payment,
  codIneligible: (cap: string) =>
    checkoutMessages.checkout.payment.codIneligible.replace("{cap}", cap),
  pilotOrderLimitTemplate: checkoutMessages.checkout.payment.pilotOrderLimit,
};

function renderFulfilment(checkoutSession: CheckoutSession, pilotMaxOrderNgwee: number | null) {
  return render(
    <StepFulfilment
      locale="en"
      session={checkoutSession}
      accessToken="token"
      labels={fulfilmentLabels}
      countdownLabels={countdownLabels}
      reservationExpiredMessage={checkoutMessages.checkout.reservationExpired}
      cartPath="/en/cart"
      pilotMaxOrderNgwee={pilotMaxOrderNgwee}
    />,
  );
}

function renderPayment(totals: PaymentOptions, pilotMaxOrderNgwee: number | null) {
  return render(
    <StepPayment
      locale="en"
      sessionId="sess-1"
      accessToken="token"
      labels={paymentLabels}
      onComplete={vi.fn()}
      preset={{ options: totals, methods: ["momo", "card"] }}
      pilotMaxOrderNgwee={pilotMaxOrderNgwee}
    />,
  );
}

describe("checkout fulfilment pilot order cap", () => {
  it("disables continue when the payable total exceeds the cap", () => {
    renderFulfilment(pickupOnlySession, 100_000);
    expect(screen.getByTestId("pilot-order-cap-notice")).toBeInTheDocument();
    expect(screen.getByTestId("checkout-fulfilment-continue")).toBeDisabled();
  });

  it("allows continue at exactly the cap", () => {
    renderFulfilment(
      {
        ...pickupOnlySession,
        subtotal_ngwee: 100_000,
        vendor_groups: [
          {
            ...pickupOnlySession.vendor_groups[0]!,
            subtotal_ngwee: 100_000,
            items: [
              {
                ...pickupOnlySession.vendor_groups[0]!.items[0]!,
                unit_price_ngwee: 100_000,
                line_total_ngwee: 100_000,
              },
            ],
          },
        ],
      },
      100_000,
    );
    expect(screen.queryByTestId("pilot-order-cap-notice")).not.toBeInTheDocument();
    expect(screen.getByTestId("checkout-fulfilment-continue")).not.toBeDisabled();
  });
});

describe("checkout payment pilot order cap", () => {
  it("disables continue when total including delivery exceeds the cap", () => {
    renderPayment(totalsOverCap, 100_000);
    expect(screen.getByTestId("pilot-order-cap-notice")).toBeInTheDocument();
    expect(screen.getByTestId("checkout-payment-continue")).toBeDisabled();
  });

  it("allows continue at exactly the cap", () => {
    renderPayment(totalsAtCap, 100_000);
    expect(screen.queryByTestId("pilot-order-cap-notice")).not.toBeInTheDocument();
    expect(screen.getByTestId("checkout-payment-continue")).not.toBeDisabled();
  });
});

describe("checkout review pilot order cap", () => {
  it("blocks place order when total including delivery exceeds the cap", async () => {
    const user = userEvent.setup();
    renderReview(totalsOverCap, 100_000);
    expect(screen.getByTestId("pilot-order-cap-notice")).toBeInTheDocument();
    await user.click(screen.getByLabelText(checkoutMessages.checkout.review.consentLabel));
    expect(screen.getByTestId("checkout-place-order")).toBeDisabled();
  });

  it("allows place order at exactly the cap", async () => {
    const user = userEvent.setup();
    const onPlaceOrder = vi.fn();
    renderReview(totalsAtCap, 100_000, onPlaceOrder);
    expect(screen.queryByTestId("pilot-order-cap-notice")).not.toBeInTheDocument();
    await user.click(screen.getByLabelText(checkoutMessages.checkout.review.consentLabel));
    expect(screen.getByTestId("checkout-place-order")).not.toBeDisabled();
  });

  it("does not block when the cap is missing", async () => {
    const user = userEvent.setup();
    renderReview(totalsOverCap, null);
    expect(screen.queryByTestId("pilot-order-cap-notice")).not.toBeInTheDocument();
    await user.click(screen.getByLabelText(checkoutMessages.checkout.review.consentLabel));
    expect(screen.getByTestId("checkout-place-order")).not.toBeDisabled();
  });
});
