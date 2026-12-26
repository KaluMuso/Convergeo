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
  codSwitchedOff: p.codSwitchedOff,
  codNotForTickets: p.codNotForTickets,
  codNotForThisOrder: p.codNotForThisOrder,
  codOpenOrderLimit: p.codOpenOrderLimit,
  codGuide: p.codGuide,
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

const base: PaymentOptions = {
  session_id: "session-1",
  subtotal_ngwee: 20_000,
  delivery_fee_ngwee: 0,
  total_ngwee: 20_000,
  cod_cap_ngwee: 50_000,
  cod_eligible: false,
};

const request = vi.fn();
vi.mock("@vergeo/config", () => ({
  ApiError: class ApiError extends Error {
    code: string;
    constructor(code: string, message: string) {
      super(message);
      this.code = code;
    }
  },
  createApiClient: () => ({
    request: (...args: unknown[]) => request(...args),
  }),
}));

afterEach(() => {
  cleanup();
  request.mockReset();
});

async function reasonShown(options: Partial<PaymentOptions>) {
  request.mockResolvedValue({ ...base, ...options });
  render(
    <StepPayment
      locale="en"
      sessionId="session-1"
      accessToken="token"
      labels={labels}
      onComplete={vi.fn()}
    />,
  );
  return screen.findByTestId("checkout-cod-unavailable");
}

describe("StepPayment when cash on delivery is not offered", () => {
  it.each([
    [{ cod_unavailable_reason: "switched_off" }, p.codSwitchedOff],
    [{ cod_unavailable_reason: "tickets" }, p.codNotForTickets],
    [{ cod_unavailable_reason: "not_for_this_order" }, p.codNotForThisOrder],
    [{ cod_unavailable_reason: "open_cash_order" }, p.codOpenOrderLimit],
    [
      { cod_unavailable_reason: "phone_not_confirmed", cod_requires_verified_phone: true },
      p.codNeedsVerifiedPhone,
    ],
    // An API from before the reason existed.
    [{ cod_requires_verified_phone: true }, p.codNeedsVerifiedPhone],
  ] as const)("gives the real reason for %o, not the limit", async (options, text) => {
    const box = await reasonShown(options);
    expect(box).toHaveTextContent(text);
    expect(box).not.toHaveTextContent(/K500/);
    expect(screen.queryByText(p.codGuide.editCart)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(p.cod)).not.toBeInTheDocument();
  });

  it.each([{ cod_unavailable_reason: "over_limit" }, {}] as const)(
    "asks to remove items only when the order is over the limit (%o)",
    async (options) => {
      const box = await reasonShown({ ...options, total_ngwee: 60_000 });
      expect(box).toHaveTextContent(/K500/);
      expect(screen.getByText(p.codGuide.editCart)).toBeInTheDocument();
    },
  );
});
