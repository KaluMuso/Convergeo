// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const signInWithOtp = vi.fn();

vi.mock("@vergeo/auth/browser-client-lazy", () => ({
  getBrowserClient: async () => ({
    auth: { signInWithOtp },
  }),
}));

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({
    session: {
      access_token: "token",
      user: { id: "user", email: "vendor@example.com" },
    },
    loading: false,
  }),
}));

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string, values?: Record<string, unknown>) =>
    values ? `${key}:${JSON.stringify(values)}` : key,
}));

vi.mock("../../listings/new/_lib/ui", () => ({
  Button: ({
    children,
    onClick,
    disabled,
    type = "button",
    className,
  }: {
    children: React.ReactNode;
    onClick?: () => void;
    disabled?: boolean;
    type?: "button" | "submit";
    className?: string;
  }) => (
    <button type={type} disabled={disabled} onClick={onClick} className={className}>
      {children}
    </button>
  ),
  FormField: ({ label, children }: { label: string; children: React.ReactNode }) => (
    <label>
      {label}
      {children}
    </label>
  ),
  Input: (props: React.InputHTMLAttributes<HTMLInputElement>) => <input {...props} />,
  Select: (props: React.SelectHTMLAttributes<HTMLSelectElement>) => <select {...props} />,
  Spinner: () => null,
}));

const getBalances = vi.fn();

vi.mock("../_lib/payouts-client", () => ({
  createPayoutsClient: () => ({ changeMethod: vi.fn(), getBalances }),
}));

import { PayoutMethodForm } from "./payout-method-form";

beforeEach(() => {
  signInWithOtp.mockResolvedValue({ error: null });
  getBalances.mockResolvedValue({
    payouts_blocked: false,
    payout_hold_until: null,
    payout_msisdn: null,
    payout_rail: null,
  });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("PayoutMethodForm", () => {
  it("uses the primary button text token on the save submit button", () => {
    render(<PayoutMethodForm locale="en" />);
    const submit = screen.getByRole("button", { name: "payouts.method.submit" });
    expect(submit.className).toContain("text-[var(--primary-btn-fg)]");
  });

  it("sends an email OTP when Send code is clicked", async () => {
    const user = userEvent.setup();
    render(<PayoutMethodForm locale="en" />);

    await user.click(screen.getByRole("button", { name: "payouts.method.sendCode" }));

    await waitFor(() => {
      expect(signInWithOtp).toHaveBeenCalledWith({
        email: "vendor@example.com",
        options: { shouldCreateUser: false },
      });
    });
    expect(screen.getByRole("button", { name: /payouts.method.resendIn/ })).toBeDisabled();
  });

  it("shows the forward-looking hold warning and no saved number when none is on file", async () => {
    render(<PayoutMethodForm locale="en" />);
    await waitFor(() => expect(getBalances).toHaveBeenCalled());
    expect(screen.getByText("payouts.method.holdWarningTitle")).toBeInTheDocument();
    expect(screen.queryByTestId("payout-saved-number")).not.toBeInTheDocument();
  });

  it("shows the saved last four digits and the forward-looking hold warning", async () => {
    getBalances.mockResolvedValue({
      payouts_blocked: false,
      payout_hold_until: "2026-12-01T10:00:00+00:00",
      payout_msisdn: "0761359005",
      payout_rail: "mtn",
    });
    render(<PayoutMethodForm locale="en" />);
    expect(await screen.findByTestId("payout-saved-number")).toHaveTextContent("9005");
    expect(screen.getByText("payouts.method.holdWarningTitle")).toBeInTheDocument();
  });
});
