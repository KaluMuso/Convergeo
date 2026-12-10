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
  }: {
    children: React.ReactNode;
    onClick?: () => void;
    disabled?: boolean;
    type?: "button" | "submit";
  }) => (
    <button type={type} disabled={disabled} onClick={onClick}>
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
const changeMethod = vi.fn();

vi.mock("../_lib/payouts-client", () => ({
  createPayoutsClient: () => ({ changeMethod, getBalances }),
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

  it("accepts an 8-digit email code without truncating and submits it whole", async () => {
    changeMethod.mockResolvedValue({
      payout_msisdn: "0761359005",
      payout_rail: "mtn",
      payout_hold_until: "2026-12-07T10:00:00+00:00",
    });
    const user = userEvent.setup();
    render(<PayoutMethodForm locale="en" />);

    await user.type(screen.getByPlaceholderText("payouts.method.msisdnPlaceholder"), "0761359005");
    const otp = screen.getByPlaceholderText("payouts.method.otpPlaceholder");
    expect(otp).toHaveAttribute("maxlength", "8");
    await user.type(otp, "12345678");
    // A 6-char cap (the old bug) would leave "123456" here.
    expect(otp).toHaveValue("12345678");

    await user.click(screen.getByRole("button", { name: "payouts.method.submit" }));
    await waitFor(() =>
      expect(changeMethod).toHaveBeenCalledWith(expect.objectContaining({ otp: "12345678" })),
    );
  });

  it("auto-selects the network from the number prefix", async () => {
    const user = userEvent.setup();
    render(<PayoutMethodForm locale="en" />);
    const select = screen.getByRole("combobox");
    expect(select).toHaveValue("mtn");

    await user.type(screen.getByPlaceholderText("payouts.method.msisdnPlaceholder"), "0971715270");
    expect(select).toHaveValue("airtel");
  });

  it("blocks Save when the chosen network does not match the number", async () => {
    const user = userEvent.setup();
    render(<PayoutMethodForm locale="en" />);
    await user.type(screen.getByPlaceholderText("payouts.method.msisdnPlaceholder"), "0971715270");
    await user.selectOptions(screen.getByRole("combobox"), "mtn");

    expect(screen.getByTestId("payout-network-mismatch")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "payouts.method.submit" })).toBeDisabled();
    expect(changeMethod).not.toHaveBeenCalled();
  });

  it("hides the 24h hold banner and saved number when no number is saved", async () => {
    render(<PayoutMethodForm locale="en" />);
    await waitFor(() => expect(getBalances).toHaveBeenCalled());
    expect(screen.queryByTestId("payout-hold-notice")).not.toBeInTheDocument();
    expect(screen.queryByTestId("payout-saved-number")).not.toBeInTheDocument();
  });

  it("hides the banner once the hold has passed but still shows the last 4 digits", async () => {
    getBalances.mockResolvedValue({
      payouts_blocked: false,
      payout_hold_until: "2026-12-01T10:00:00+00:00",
      payout_msisdn: "0761359005",
      payout_rail: "mtn",
    });
    render(<PayoutMethodForm locale="en" />);
    expect(await screen.findByTestId("payout-saved-number")).toHaveTextContent("9005");
    expect(screen.queryByTestId("payout-hold-notice")).not.toBeInTheDocument();
  });

  it("shows the banner only while the hold is in the future", async () => {
    getBalances.mockResolvedValue({
      payouts_blocked: true,
      payout_hold_until: "2099-01-01T00:00:00+00:00",
      payout_msisdn: "0761359005",
      payout_rail: "mtn",
    });
    render(<PayoutMethodForm locale="en" />);
    expect(await screen.findByTestId("payout-hold-notice")).toBeInTheDocument();
  });

  it("shows the hold end time in Lusaka on the banner", async () => {
    getBalances.mockResolvedValue({
      payouts_blocked: true,
      payout_hold_until: "2026-12-07T06:51:00.000Z",
      payout_msisdn: "0761359005",
      payout_rail: "mtn",
    });
    render(<PayoutMethodForm locale="en" />);
    const body = await screen.findByTestId("payout-hold-notice-body");
    expect(body).toHaveTextContent("Mon, 7 Dec, 08:51");
  });
});
