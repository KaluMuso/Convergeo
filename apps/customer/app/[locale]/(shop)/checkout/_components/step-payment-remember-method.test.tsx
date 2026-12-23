// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";

import { PAYMENT_METHOD_STORAGE_KEY, StepPayment, type PaymentOptions } from "./step-payment";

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

const codOk: PaymentOptions = {
  session_id: "session-1",
  subtotal_ngwee: 15_000,
  delivery_fee_ngwee: 3_000,
  total_ngwee: 18_000,
  cod_cap_ngwee: 50_000,
  cod_eligible: true,
  available_methods: ["momo", "card", "cod"],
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
    request: vi.fn().mockResolvedValue(codOk),
  }),
}));

afterEach(() => {
  cleanup();
  window.sessionStorage.clear();
});

function mount() {
  return render(
    <StepPayment
      locale="en"
      sessionId="session-1"
      accessToken="token"
      labels={labels}
      onComplete={() => undefined}
    />,
  );
}

describe("StepPayment remembers the cash choice across a checkout restart", () => {
  it("starts on Mobile Money when nothing was chosen before", async () => {
    mount();
    const momo = await screen.findByRole("radio", { name: p.momo });
    expect(momo).toBeChecked();
  });

  it("keeps cash selected when checkout restarts (remount) after the buyer picked cash", async () => {
    const first = mount();
    fireEvent.click(await screen.findByRole("radio", { name: p.cod }));
    expect(window.sessionStorage.getItem(PAYMENT_METHOD_STORAGE_KEY)).toBe("cod");
    first.unmount();

    mount();
    expect(await screen.findByRole("radio", { name: p.cod })).toBeChecked();
    expect(screen.getByRole("radio", { name: p.momo })).not.toBeChecked();
  });

  it("falls back to an offered method when the remembered one is no longer offered", async () => {
    window.sessionStorage.setItem(PAYMENT_METHOD_STORAGE_KEY, "cod");
    codOk.available_methods = ["momo", "card"];
    codOk.cod_eligible = false;
    try {
      mount();
      expect(await screen.findByRole("radio", { name: p.momo })).toBeChecked();
    } finally {
      codOk.available_methods = ["momo", "card", "cod"];
      codOk.cod_eligible = true;
    }
  });

  it("ignores garbage in storage", async () => {
    window.sessionStorage.setItem(PAYMENT_METHOD_STORAGE_KEY, "bitcoin");
    mount();
    expect(await screen.findByRole("radio", { name: p.momo })).toBeChecked();
  });
});
