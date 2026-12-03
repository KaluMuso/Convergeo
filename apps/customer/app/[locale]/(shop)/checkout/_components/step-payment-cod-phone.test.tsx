// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";

import { StepPayment, type PaymentOptions } from "./step-payment";

const p = checkoutMessages.checkout.payment;

const labels = {
  title: p.title,
  subtitle: p.subtitle,
  momo: p.momo,
  card: p.card,
  cod: p.cod,
  momoHelp: p.momoHelp,
  cardHelp: p.cardHelp,
  codHelp: p.codHelp,
  railMtn: p.railMtn,
  railAirtel: p.railAirtel,
  payerLabel: p.payerLabel,
  payerHelp: p.payerHelp,
  payerPlaceholder: p.payerPlaceholder,
  countryCode: p.countryCode,
  nationalNumber: p.nationalNumber,
  cardExplainer: p.cardExplainer,
  escrowExplainer: p.escrowExplainer,
  codIneligible: (cap: string) => p.codIneligible.replace("{cap}", cap),
  codUnavailableTitle: p.codUnavailableTitle,
  codNeedsVerifiedPhone: p.codNeedsVerifiedPhone,
  selected: p.selected,
  unavailable: p.unavailable,
  continue: p.continue,
  loading: p.loading,
  required: p.required,
  invalidPayer: p.invalidPayer,
  railRequired: p.railRequired,
  codRejected: p.codRejected,
  railRejected: p.railRejected,
  error: p.error,
  paymentsDisabled: p.paymentsDisabled,
};

const withinCapNoVerifiedPhone: PaymentOptions = {
  session_id: "session-1",
  subtotal_ngwee: 20_000,
  delivery_fee_ngwee: 0,
  total_ngwee: 20_000,
  cod_cap_ngwee: 50_000,
  cod_eligible: false,
  cod_requires_verified_phone: true,
};

vi.mock("@vergeo/config", () => ({
  ApiError: class ApiError extends Error {
    code: string;
    constructor(code: string, message: string) {
      super(message);
      this.code = code;
    }
  },
  createApiClient: () => ({
    request: vi.fn().mockResolvedValue(withinCapNoVerifiedPhone),
  }),
}));

afterEach(() => {
  cleanup();
});

describe("StepPayment without a verified phone (pilot)", () => {
  it("explains that cash on delivery needs a verified phone, not that the order is over the cap", async () => {
    render(
      <StepPayment
        locale="en"
        sessionId="session-1"
        accessToken="token"
        labels={labels}
        onComplete={vi.fn()}
      />,
    );

    expect(await screen.findByTestId("checkout-cod-needs-verified-phone")).toHaveTextContent(
      p.codNeedsVerifiedPhone,
    );
    expect(screen.queryByLabelText(p.cod)).not.toBeInTheDocument();
    expect(screen.queryByText(/500/)).not.toBeInTheDocument();
  });
});
