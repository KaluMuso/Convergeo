// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { StepReview } from "../checkout/_components/step-review";

import type { PaymentOptions } from "../checkout/_components/step-payment";

const pilotCapState = { ngwee: 100_000 as number | null };

vi.mock("@/lib/use-pilot-order-cap", () => ({
  usePilotOrderCapNgwee: () => pilotCapState.ngwee,
}));

const totals: PaymentOptions = {
  session_id: "sess-1",
  subtotal_ngwee: 95_000,
  delivery_fee_ngwee: 10_000,
  total_ngwee: 105_000,
  cod_cap_ngwee: 50_000,
  cod_eligible: false,
};

const baseLabels = {
  title: "Review",
  subtitle: "Check",
  lineItems: "Items",
  qtyTemplate: "×{qty}",
  saleUnits: { each: "each", metre: "m", kg: "kg", litre: "L", bag: "bag", sqm: "sqm" },
  madeToOrderLeadTime: "{days} days",
  subtotal: "Subtotal",
  deliveryFees: "Delivery",
  total: "Total",
  paymentMethod: "Pay",
  methodMomo: "MoMo",
  methodCard: "Card",
  methodCod: "COD",
  railMtn: "MTN",
  railAirtel: "Airtel",
  payerNumber: "{number}",
  escrowTitle: "How",
  escrowStep1: "1",
  escrowStep2: "2",
  escrowStep3: "3",
  consentLabel: "Agree",
  consentRequired: "Need agree",
  placeOrder: "Place order",
  loading: "…",
  placingOrder: "Placing…",
  placeOrderUnavailable: "Unavailable",
  whatHappensNext: "Next",
  nextMomo: "MoMo next",
  nextCard: "Card next",
  nextCod: "COD next",
} as const;

describe("pilot order limit on checkout review", () => {
  beforeEach(() => {
    pilotCapState.ngwee = 100_000;
  });

  afterEach(() => {
    cleanup();
  });

  it("disables place order and shows the cap message when total including delivery is over the cap", () => {
    render(
      <StepReview
        locale="en"
        session={{
          session_id: "sess-1",
          expires_at: new Date(Date.now() + 60_000).toISOString(),
          subtotal_ngwee: 95_000,
          vendor_groups: [],
          reservation_ttl_min: 15,
          contact_skipped: true,
        }}
        totals={totals}
        payment={{ method: "momo", rail: "mtn", payer_number: "+260971000001" }}
        labels={baseLabels}
        pilotOrderLimitTemplate="Max {limit} during pilot."
        onPlaceOrder={() => undefined}
      />,
    );

    expect(screen.getByTestId("pilot-order-limit-alert")).toHaveTextContent("Max K1,000.00");
    expect(screen.getByTestId("checkout-place-order")).toBeDisabled();
  });

  it("allows place order when total is exactly at the cap", () => {
    render(
      <StepReview
        locale="en"
        session={{
          session_id: "sess-1",
          expires_at: new Date(Date.now() + 60_000).toISOString(),
          subtotal_ngwee: 90_000,
          vendor_groups: [],
          reservation_ttl_min: 15,
          contact_skipped: true,
        }}
        totals={{
          ...totals,
          subtotal_ngwee: 90_000,
          delivery_fee_ngwee: 10_000,
          total_ngwee: 100_000,
        }}
        payment={{ method: "momo", rail: "mtn", payer_number: "+260971000001" }}
        labels={baseLabels}
        pilotOrderLimitTemplate="Max {limit} during pilot."
        onPlaceOrder={() => undefined}
      />,
    );

    expect(screen.queryByTestId("pilot-order-limit-alert")).not.toBeInTheDocument();
  });

  it("does not block when the cap is not configured", () => {
    pilotCapState.ngwee = null;
    render(
      <StepReview
        locale="en"
        session={{
          session_id: "sess-1",
          expires_at: new Date(Date.now() + 60_000).toISOString(),
          subtotal_ngwee: 500_000,
          vendor_groups: [],
          reservation_ttl_min: 15,
          contact_skipped: true,
        }}
        totals={{ ...totals, total_ngwee: 550_000 }}
        payment={{ method: "momo", rail: "mtn", payer_number: "+260971000001" }}
        labels={baseLabels}
        pilotOrderLimitTemplate="Max {limit} during pilot."
        onPlaceOrder={() => undefined}
      />,
    );

    expect(screen.queryByTestId("pilot-order-limit-alert")).not.toBeInTheDocument();
  });
});
