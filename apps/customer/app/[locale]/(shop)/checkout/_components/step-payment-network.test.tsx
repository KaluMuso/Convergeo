// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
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
  selected: p.selected,
  unavailable: p.unavailable,
  continue: p.continue,
  loading: p.loading,
  required: p.required,
  invalidPayer: p.invalidPayer,
  railRequired: p.railRequired,
  codRejected: p.codRejected,
  railRejected: p.railRejected,
  railMismatch: p.railMismatch,
  railZamtel: p.railZamtel,
  error: p.error,
  paymentsDisabled: p.paymentsDisabled,
};

const options: PaymentOptions = {
  session_id: "session-1",
  subtotal_ngwee: 1_000,
  delivery_fee_ngwee: 0,
  total_ngwee: 1_000,
  cod_cap_ngwee: 50_000,
  cod_eligible: true,
};

vi.mock("@vergeo/config", () => ({
  ApiError: class ApiError extends Error {},
  createApiClient: () => ({ request: vi.fn().mockResolvedValue(options) }),
}));

afterEach(cleanup);

async function setup() {
  const onComplete = vi.fn();
  render(
    <StepPayment
      locale="en"
      sessionId="session-1"
      accessToken="token"
      labels={labels}
      onComplete={onComplete}
    />,
  );
  const input = await screen.findByLabelText(p.nationalNumber);
  return { input, onComplete };
}

describe("StepPayment network from number prefix", () => {
  it("auto-selects Airtel for a 097 number (order 13645793)", async () => {
    const user = userEvent.setup();
    const { input } = await setup();
    expect(screen.getByTestId("payment-rail-mtn")).toHaveAttribute("data-selected", "true");

    await user.type(input, "971715270");

    expect(screen.getByTestId("payment-rail-airtel")).toHaveAttribute("data-selected", "true");
    expect(screen.getByTestId("payment-rail-mtn")).toHaveAttribute("data-selected", "false");
  });

  it("auto-selects MTN for a 076 number after Airtel was picked", async () => {
    const user = userEvent.setup();
    const { input } = await setup();
    await user.click(screen.getByTestId("payment-rail-airtel"));
    await user.type(input, "761234567");
    expect(screen.getByTestId("payment-rail-mtn")).toHaveAttribute("data-selected", "true");
  });

  it("blocks Continue when the buyer picks a network that does not match the number", async () => {
    const user = userEvent.setup();
    const { input, onComplete } = await setup();
    await user.type(input, "971715270");
    await user.click(screen.getByLabelText(p.railMtn));

    expect(screen.getByText(p.railMismatch)).toBeInTheDocument();
    const continueButton = screen.getByRole("button", { name: p.continue });
    expect(continueButton).toBeDisabled();
    await user.click(continueButton);
    expect(onComplete).not.toHaveBeenCalled();
  });

  it("blocks a Zamtel number with its own message", async () => {
    const user = userEvent.setup();
    const { input } = await setup();
    await user.type(input, "951234567");
    expect(screen.getByText(p.railZamtel)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: p.continue })).toBeDisabled();
  });
});
