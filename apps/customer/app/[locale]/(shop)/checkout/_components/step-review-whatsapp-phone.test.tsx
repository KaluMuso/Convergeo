// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";

import { StepReview } from "./step-review";

import type { CheckoutSession } from "./step-fulfilment";
import type { PaymentOptions } from "./step-payment";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
}));

const session = {
  session_id: "sess-1",
  expires_at: new Date(Date.now() + 600_000).toISOString(),
  reservation_ttl_min: 15,
  subtotal_ngwee: 10_000,
  contact_skipped: false,
  vendor_groups: [],
} satisfies CheckoutSession;

const totals: PaymentOptions = {
  session_id: "sess-1",
  subtotal_ngwee: 10_000,
  delivery_fee_ngwee: 0,
  total_ngwee: 10_000,
  cod_cap_ngwee: 50_000,
  cod_eligible: true,
};

const r = checkoutMessages.checkout.review;
const labels = {
  title: r.title,
  subtitle: r.subtitle,
  lineItems: r.lineItems,
  qtyTemplate: r.qty,
  subtotal: r.subtotal,
  deliveryFees: r.deliveryFees,
  total: r.total,
  paymentMethod: r.paymentMethod,
  methodMomo: r.methodMomo,
  methodCard: r.methodCard,
  methodCod: r.methodCod,
  railMtn: r.railMtn,
  railAirtel: r.railAirtel,
  payerNumber: r.payerNumber,
  whatsappUpdatesTo: r.whatsappUpdatesTo,
  escrowTitle: r.escrowTitle,
  escrowStep1: r.escrowStep1,
  escrowStep2: r.escrowStep2,
  escrowStep3: r.escrowStep3,
  consentLabel: r.consentLabel,
  consentRequired: r.consentRequired,
  placeOrder: r.placeOrder,
  loading: r.loading,
  placingOrder: r.placingOrder,
  placeOrderUnavailable: r.placeOrderUnavailable,
  whatHappensNext: r.whatHappensNext,
  nextMomo: r.nextMomo,
  nextCard: r.nextCard,
  nextCod: r.nextCod,
  saleUnits: checkoutMessages.cart.saleUnits,
  madeToOrderLeadTime: checkoutMessages.cart.madeToOrderLeadTime,
};

function renderReview(whatsappUpdatesPhone?: string | null) {
  return render(
    <NextIntlClientProvider
      locale="en"
      messages={{
        checkout: { cart: checkoutMessages.cart, ...checkoutMessages.checkout },
      }}
    >
      <StepReview
        locale="en"
        session={session}
        totals={totals}
        payment={{ method: "cod", rail: null, payer_number: null }}
        labels={labels}
        fulfilment={{ groups: [], landmark: null }}
        whatsappUpdatesPhone={whatsappUpdatesPhone}
      />
    </NextIntlClientProvider>,
  );
}

afterEach(cleanup);

describe("StepReview WhatsApp updates number", () => {
  it("shows which number gets WhatsApp updates so a typo can be fixed", () => {
    renderReview("+260971234567");
    expect(screen.getByTestId("review-whatsapp-updates")).toHaveTextContent(
      "WhatsApp updates go to +260971234567",
    );
  });

  it("shows nothing when the fallback does not apply", () => {
    renderReview(null);
    expect(screen.queryByTestId("review-whatsapp-updates")).not.toBeInTheDocument();
  });
});
