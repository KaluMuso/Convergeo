// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const signInWithOtp = vi.fn();
const verifyOtp = vi.fn();
const exchangeCodeForSession = vi.fn();
const getSession = vi.fn();
const getPreferences = vi.fn();
const { getReadyCustomerSession } = vi.hoisted(() => ({
  getReadyCustomerSession: vi.fn(),
}));

vi.mock("@vergeo/auth/browser-client-lazy", () => ({
  getBrowserClient: async () => ({
    auth: {
      signInWithOtp,
      verifyOtp,
      exchangeCodeForSession,
      getSession,
    },
  }),
}));

vi.mock("../../account/_components/account-api", () => ({
  createAccountApiClient: () => ({
    getPreferences,
  }),
}));

vi.mock("../../../../lib/customer-session", () => ({
  getReadyCustomerSession,
}));

const push = vi.fn();
const refresh = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, refresh }),
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.useRealTimers();
});

beforeEach(() => {
  signInWithOtp.mockResolvedValue({ error: null });
  verifyOtp.mockResolvedValue({ error: null });
  getSession.mockResolvedValue({ data: { session: { access_token: "tok" } } });
  getPreferences.mockResolvedValue({
    onboarding: { completed_at: "2026-01-01T00:00:00Z" },
  });
  getReadyCustomerSession.mockResolvedValue({ access_token: "tok" });
});

import { OtpForm } from "./otp-form";
import { PhoneForm } from "./phone-form";
import { ResendCountdown } from "./resend-countdown";

const phoneLabels = {
  countryCode: "Country code",
  nationalNumber: "Phone number",
  phoneLabel: "Mobile number",
  phoneHelp: "SMS help",
  phonePlaceholder: "97 123 4567",
  submit: "Continue",
  loading: "Loading",
  required: "Required",
  invalidPhone: "Invalid phone",
  sendFailed: "Send failed",
  throttled: "Try again in {seconds} seconds",
};

const otpLabels = {
  ariaGroup: "Verification code",
  digitLabel: "Digit {position} of {total}",
  submit: "Verify",
  loading: "Verifying",
  resend: "Resend code",
  resendIn: "Resend in {seconds}s",
  changePhone: "Change phone",
  wrongCode: "Wrong code",
  expired: "Expired",
  throttled: "Try again in {seconds} seconds",
  generic: "Generic error",
  sendFailed: "Send failed",
};

describe("PhoneForm", () => {
  it("does not show required copy on a fresh form", () => {
    render(<PhoneForm locale="en" labels={phoneLabels} otpPath="/otp" mode="signup" />);
    expect(screen.queryByText("Required")).not.toBeInTheDocument();
  });

  it.each(["login", "signup"] as const)(
    "keeps the +260 prefix bounded and the numeric input accessible in %s mode",
    async (mode) => {
      const user = userEvent.setup();
      render(<PhoneForm locale="en" labels={phoneLabels} otpPath="/otp" mode={mode} />);

      const countryCode = screen.getByRole("textbox", { name: "Country code" });
      const phoneNumber = screen.getByRole("textbox", { name: "Phone number" });
      expect(countryCode).toHaveValue("+260");
      expect(countryCode).toHaveAttribute("readonly");
      expect(countryCode.parentElement).toHaveClass("w-24", "shrink-0");
      expect(phoneNumber).toHaveAttribute("inputmode", "numeric");
      expect(phoneNumber.parentElement).toHaveClass("min-w-0", "flex-1");

      await user.type(phoneNumber, "971234567");
      expect(phoneNumber).toHaveValue("971234567");
      expect(countryCode).toHaveValue("+260");
      expect(signInWithOtp).not.toHaveBeenCalled();
    },
  );

  it("invokes onEmailFallback when the help-line email control is clicked", async () => {
    const user = userEvent.setup();
    const onEmailFallback = vi.fn();
    render(
      <PhoneForm
        locale="en"
        labels={{
          ...phoneLabels,
          phoneHelp: "We will send a code to your phone. No code?",
        }}
        otpPath="/otp"
        emailFallbackLabel="Use email instead"
        onEmailFallback={onEmailFallback}
      />,
    );

    const help = screen.getByText("We will send a code to your phone. No code?").closest("p");
    await user.click(
      within(help as HTMLElement).getByRole("button", {
        name: "Use email instead",
      }),
    );

    expect(onEmailFallback).toHaveBeenCalledTimes(1);
  });

  it("routes to OTP after successful phone submit", async () => {
    const user = userEvent.setup();
    render(<PhoneForm locale="en" labels={phoneLabels} otpPath="/otp" />);

    await user.type(screen.getByLabelText("Phone number"), "971234567");
    await user.click(screen.getByRole("button", { name: "Continue" }));

    await waitFor(() => {
      expect(signInWithOtp).toHaveBeenCalledWith({
        phone: "+260971234567",
        options: { shouldCreateUser: false },
      });
      expect(push).toHaveBeenCalledWith("/en/otp?phone=%2B260971234567&flow=signin");
    });
  });

  it("does not promise a 60 second wait when the phone code limit answers 429", async () => {
    const user = userEvent.setup();
    signInWithOtp.mockResolvedValueOnce({ error: { status: 429 } });
    render(<PhoneForm locale="en" labels={phoneLabels} otpPath="/otp" />);

    await user.type(screen.getByLabelText("Phone number"), "971234567");
    await user.click(screen.getByRole("button", { name: "Continue" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(phoneLabels.sendFailed);
    });
    expect(screen.getByRole("alert")).not.toHaveTextContent("60");
  });

  it("sign-in (login mode) never asks Auth to create an account", async () => {
    const user = userEvent.setup();
    render(<PhoneForm locale="en" labels={phoneLabels} otpPath="/otp" mode="login" />);
    await user.type(screen.getByLabelText("Phone number"), "971234567");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await waitFor(() => expect(signInWithOtp).toHaveBeenCalled());
    expect(signInWithOtp.mock.calls[0]![0]).toMatchObject({ options: { shouldCreateUser: false } });
  });

  it("sign-in: a refused number (no account) goes to the same code page as an accepted one", async () => {
    async function submit(result: unknown) {
      push.mockClear();
      signInWithOtp.mockReset();
      signInWithOtp.mockResolvedValue(result);
      const user = userEvent.setup();
      const view = render(
        <PhoneForm locale="en" labels={phoneLabels} otpPath="/otp" mode="login" />,
      );
      await user.type(screen.getByLabelText("Phone number"), "971234567");
      await user.click(screen.getByRole("button", { name: "Continue" }));
      await waitFor(() => expect(push).toHaveBeenCalled());
      const target = String(push.mock.calls.at(-1)?.[0]);
      const alerts = screen.queryAllByRole("alert").length;
      view.unmount();
      return { target, alerts };
    }
    const accepted = await submit({ error: null });
    const refused = await submit({
      error: { status: 422, message: "Signups not allowed for otp" },
    });
    const hook503 = await submit({
      error: { name: "AuthRetryableFetchError", status: 503, message: "unavailable" },
    });
    expect(accepted.target).toBe("/en/otp?phone=%2B260971234567&flow=signin");
    expect(refused).toEqual(accepted);
    expect(hook503).toEqual(accepted);
  });

  it("sign-in: a lost connection keeps its own message and does not go to the code page", async () => {
    const user = userEvent.setup();
    signInWithOtp.mockResolvedValueOnce({
      error: { name: "AuthRetryableFetchError", status: 0, message: "fetch failed" },
    });
    render(<PhoneForm locale="en" labels={phoneLabels} otpPath="/otp" mode="login" />);
    await user.type(screen.getByLabelText("Phone number"), "971234567");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(phoneLabels.sendFailed);
    });
    expect(push).not.toHaveBeenCalled();
  });

  it("sign-up: a refused send still shows the send-failed text (not neutralised)", async () => {
    const user = userEvent.setup();
    signInWithOtp.mockResolvedValueOnce({ error: { status: 422, message: "nope" } });
    render(<PhoneForm locale="en" labels={phoneLabels} otpPath="/otp" mode="signup" />);
    await user.type(screen.getByLabelText("Phone number"), "971234567");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(phoneLabels.sendFailed);
    });
  });

  it("sign-up: an accepted send goes to the code page without the sign-in flow marker", async () => {
    const user = userEvent.setup();
    signInWithOtp.mockResolvedValueOnce({ error: null });
    render(<PhoneForm locale="en" labels={phoneLabels} otpPath="/otp" mode="signup" />);
    await user.type(screen.getByLabelText("Phone number"), "971234567");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await waitFor(() => {
      expect(push).toHaveBeenCalledWith("/en/otp?phone=%2B260971234567");
    });
  });

  it("shows its own code-limit text when the code limit answers 429", async () => {
    const user = userEvent.setup();
    signInWithOtp.mockResolvedValueOnce({ error: { status: 429 } });
    render(
      <PhoneForm
        locale="en"
        labels={{ ...phoneLabels, codeLimit: "Too many codes. Wait 10 minutes." }}
        otpPath="/otp"
      />,
    );

    await user.type(screen.getByLabelText("Phone number"), "971234567");
    await user.click(screen.getByRole("button", { name: "Continue" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Too many codes. Wait 10 minutes.");
    });
    expect(screen.getByRole("alert")).not.toHaveTextContent(phoneLabels.sendFailed);
  });

  it("keeps the send-failed text for other send errors even when a code-limit text exists", async () => {
    const user = userEvent.setup();
    signInWithOtp.mockResolvedValueOnce({ error: { status: 400, code: "unexpected_failure" } });
    render(
      <PhoneForm
        locale="en"
        labels={{ ...phoneLabels, codeLimit: "Too many codes. Wait 10 minutes." }}
        otpPath="/otp"
        mode="signup"
      />,
    );

    await user.type(screen.getByLabelText("Phone number"), "971234567");
    await user.click(screen.getByRole("button", { name: "Continue" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(phoneLabels.sendFailed);
    });
  });

  /**
   * Run #70 product defect: middleware bounces a protected route to
   * `/{locale}/login?next=<destination>`, the login page reads `next`
   * correctly, and AuthLoginShell forwarded it to the email/OAuth legs — but
   * PhoneForm built its OTP URL from `{ phone }` alone, so the phone leg threw
   * the destination away and every phone login landed on the portal home.
   */
  it("carries a safe next destination into the OTP URL", async () => {
    const user = userEvent.setup();
    render(<PhoneForm locale="en" labels={phoneLabels} otpPath="/otp" nextParam="/en/services" />);

    await user.type(screen.getByLabelText("Phone number"), "971234567");
    await user.click(screen.getByRole("button", { name: "Continue" }));

    await waitFor(() => {
      expect(push).toHaveBeenCalledWith(
        "/en/otp?phone=%2B260971234567&flow=signin&next=%2Fen%2Fservices",
      );
    });
  });

  it("preserves a deeper destination path unchanged", async () => {
    const user = userEvent.setup();
    render(
      <PhoneForm
        locale="en"
        labels={phoneLabels}
        otpPath="/otp"
        nextParam="/en/events/synthetic-event/scan"
      />,
    );

    await user.type(screen.getByLabelText("Phone number"), "971234567");
    await user.click(screen.getByRole("button", { name: "Continue" }));

    await waitFor(() => {
      expect(push).toHaveBeenCalled();
    });
    const target = new URL(String(push.mock.calls.at(-1)?.[0]), "https://vendor.test");
    expect(target.pathname).toBe("/en/otp");
    expect(target.searchParams.get("phone")).toBe("+260971234567");
    expect(target.searchParams.get("next")).toBe("/en/events/synthetic-event/scan");
  });

  it("without a next param, the OTP URL is byte-identical to the previous behavior", async () => {
    const user = userEvent.setup();
    render(<PhoneForm locale="en" labels={phoneLabels} otpPath="/otp" nextParam={null} />);

    await user.type(screen.getByLabelText("Phone number"), "971234567");
    await user.click(screen.getByRole("button", { name: "Continue" }));

    await waitFor(() => {
      expect(push).toHaveBeenCalledWith("/en/otp?phone=%2B260971234567&flow=signin");
    });
  });

  it("refuses to echo an attacker-controlled external destination into the OTP URL", async () => {
    const user = userEvent.setup();
    render(
      <PhoneForm
        locale="en"
        labels={phoneLabels}
        otpPath="/otp"
        nextParam="https://evil.test/steal"
      />,
    );

    await user.type(screen.getByLabelText("Phone number"), "971234567");
    await user.click(screen.getByRole("button", { name: "Continue" }));

    await waitFor(() => {
      expect(push).toHaveBeenCalledWith("/en/otp?phone=%2B260971234567&flow=signin");
    });
    expect(String(push.mock.calls.at(-1)?.[0])).not.toContain("evil.test");
  });
});

describe("OtpForm", () => {
  it("offers the say-Hi link only while phone sign-in is on", () => {
    vi.stubEnv("NEXT_PUBLIC_WHATSAPP_SENDER", "+260900000001");
    const form = (
      <OtpForm
        signIn={false}
        locale="en"
        phone="+260971234567"
        labels={{
          ...otpLabels,
          sayHiHint: "Code not arriving?",
          sayHiLink: "Say Hi",
        }}
        loginPath="/login"
        defaultNextPath="/en"
      />
    );
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "false");
    const off = render(form);
    expect(screen.queryByRole("link", { name: "Say Hi" })).not.toBeInTheDocument();
    off.unmount();

    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "true");
    render(form);
    expect(screen.getByRole("link", { name: "Say Hi" })).toBeInTheDocument();
    vi.unstubAllEnvs();
  });

  async function fillOtp(user: ReturnType<typeof userEvent.setup>) {
    const group = screen.getByRole("group", { name: "Verification code" });
    const inputs = group.querySelectorAll("input");
    for (let index = 0; index < 6; index += 1) {
      await user.type(inputs[index]!, String(index + 1));
    }
  }

  it("shows wrong-code error on invalid OTP", async () => {
    verifyOtp.mockResolvedValue({ error: { message: "Invalid OTP" } });
    const user = userEvent.setup();

    render(
      <OtpForm
        signIn={false}
        locale="en"
        phone="+260971234567"
        labels={otpLabels}
        loginPath="/login"
        defaultNextPath="/en"
      />,
    );

    await fillOtp(user);
    await user.click(screen.getByRole("button", { name: "Verify" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Wrong code");
    });
  });

  it("shows throttled retry-after message", async () => {
    verifyOtp.mockResolvedValue({ error: { status: 429, retryAfter: 42 } });
    const user = userEvent.setup();

    render(
      <OtpForm
        signIn={false}
        locale="en"
        phone="+260971234567"
        labels={otpLabels}
        loginPath="/login"
        defaultNextPath="/en"
      />,
    );

    await fillOtp(user);
    await user.click(screen.getByRole("button", { name: "Verify" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Try again in 42 seconds");
    });
  });

  it("completes happy path on valid OTP", async () => {
    verifyOtp.mockResolvedValue({ error: null });
    const user = userEvent.setup();

    render(
      <OtpForm
        signIn={false}
        locale="en"
        phone="+260971234567"
        labels={otpLabels}
        loginPath="/login"
        defaultNextPath="/en"
      />,
    );

    // No Verify click: OtpField auto-submits on the sixth digit, so filling the
    // code IS the submission. On success the form stays locked through the
    // navigation transition (the button reads "Verifying"), which is the whole
    // point of the single-flight guard — see the OtpForm single-flight block.
    await fillOtp(user);

    await waitFor(() => {
      expect(verifyOtp).toHaveBeenCalledWith({
        phone: "+260971234567",
        token: "123456",
        type: "sms",
      });
      expect(getReadyCustomerSession).toHaveBeenCalledWith();
      expect(getPreferences).toHaveBeenCalled();
      expect(push).toHaveBeenCalledWith("/en");
      expect(refresh).toHaveBeenCalled();
    });
  });

  it("retries failed post-auth reconciliation without consuming the OTP twice", async () => {
    verifyOtp.mockResolvedValue({ error: null });
    getReadyCustomerSession
      .mockRejectedValueOnce(new Error("merge failed"))
      .mockResolvedValueOnce({ access_token: "tok" });
    const user = userEvent.setup();

    render(
      <OtpForm
        signIn={false}
        locale="en"
        phone="+260971234567"
        labels={otpLabels}
        loginPath="/login"
        defaultNextPath="/en"
      />,
    );

    await fillOtp(user);
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Generic error");
    });

    expect(verifyOtp).toHaveBeenCalledTimes(1);
    expect(getReadyCustomerSession).toHaveBeenCalledTimes(1);
    expect(push).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Verify" }));

    await waitFor(() => {
      expect(getReadyCustomerSession).toHaveBeenCalledTimes(2);
      expect(push).toHaveBeenCalledWith("/en");
    });
    expect(verifyOtp).toHaveBeenCalledTimes(1);
  });

  it("vendor OTP never calls customer preferences", async () => {
    verifyOtp.mockResolvedValue({ error: null });
    const user = userEvent.setup();

    render(
      <OtpForm
        signIn={false}
        locale="en"
        phone="+260971234567"
        labels={otpLabels}
        loginPath="/login"
        portal="vendor"
        defaultNextPath="/en"
        nextParam="/en/listings"
      />,
    );

    await fillOtp(user);

    await waitFor(() => {
      expect(verifyOtp).toHaveBeenCalled();
      expect(getReadyCustomerSession).not.toHaveBeenCalled();
      expect(getPreferences).not.toHaveBeenCalled();
      expect(push).toHaveBeenCalledWith("/en/listings");
    });
  });

  /**
   * Single-flight regression (Run #68).
   *
   * OtpForm has two verification triggers — OtpField's `onComplete` on the
   * sixth digit, and the Verify button — and its old guard was a `loading`
   * React state flag that only becomes true on the next render commit. A
   * redundant Verify interaction landing before that commit slipped through and
   * fired a SECOND verifyOtp for the same single-use code, which is what Run
   * #68's Vendor traces show as two POSTs to /auth/v1/verify.
   *
   * OtpForm is shared by both portals (apps/vendor/.../otp/page.tsx imports
   * this very component), so both are asserted.
   */
  describe("single-flight verification", () => {
    it("auto-submit plus a redundant Verify click sends exactly one verifyOtp (customer)", async () => {
      verifyOtp.mockResolvedValue({ error: null });
      const user = userEvent.setup();

      render(
        <OtpForm
          signIn={false}
          locale="en"
          phone="+260971234567"
          labels={otpLabels}
          loginPath="/login"
          defaultNextPath="/en"
        />,
      );

      await fillOtp(user);
      // Matches the submit control in EITHER state ("Verify" idle / "Verifying"
      // while a flight is held), so this fails on the call count below rather
      // than on a name lookup if the guard ever regresses.
      const submitButton = screen.getByRole("button", { name: /^verify/i });
      await user.click(submitButton).catch(() => undefined);

      await waitFor(() => {
        expect(push).toHaveBeenCalledWith("/en");
      });
      expect(verifyOtp).toHaveBeenCalledTimes(1);
    });

    it("auto-submit plus a redundant Verify click sends exactly one verifyOtp (vendor)", async () => {
      verifyOtp.mockResolvedValue({ error: null });
      const user = userEvent.setup();

      render(
        <OtpForm
          signIn={false}
          locale="en"
          phone="+260971234567"
          labels={otpLabels}
          loginPath="/login"
          portal="vendor"
          defaultNextPath="/en"
          nextParam="/en/listings"
        />,
      );

      await fillOtp(user);
      const submitButton = screen.getByRole("button", { name: /^verify/i });
      await user.click(submitButton).catch(() => undefined);

      await waitFor(() => {
        expect(push).toHaveBeenCalledWith("/en/listings");
      });
      expect(verifyOtp).toHaveBeenCalledTimes(1);
      expect(getPreferences).not.toHaveBeenCalled();
    });

    it("stays locked after a successful verify so the spent code cannot be resubmitted", async () => {
      verifyOtp.mockResolvedValue({ error: null });
      const user = userEvent.setup();

      render(
        <OtpForm
          signIn={false}
          locale="en"
          phone="+260971234567"
          labels={otpLabels}
          loginPath="/login"
          portal="vendor"
          defaultNextPath="/en"
        />,
      );

      await fillOtp(user);
      await waitFor(() => {
        expect(push).toHaveBeenCalled();
      });

      // Re-entering a digit must not re-arm submission: the code is consumed
      // and navigation is in flight, so a second verifyOtp could only fail.
      const group = screen.getByRole("group", { name: "Verification code" });
      const inputs = group.querySelectorAll("input");
      await user.type(inputs[5]!, "9").catch(() => undefined);

      expect(verifyOtp).toHaveBeenCalledTimes(1);
    });

    it("re-arms submission after a rejected code so the user can retry", async () => {
      verifyOtp.mockResolvedValue({ error: { message: "Invalid OTP" } });
      const user = userEvent.setup();

      render(
        <OtpForm
          signIn={false}
          locale="en"
          phone="+260971234567"
          labels={otpLabels}
          loginPath="/login"
          defaultNextPath="/en"
        />,
      );

      await fillOtp(user);
      await waitFor(() => {
        expect(screen.getByRole("alert")).toHaveTextContent("Wrong code");
      });
      expect(verifyOtp).toHaveBeenCalledTimes(1);

      // A rejection is recoverable — the lock must have been released.
      await user.click(screen.getByRole("button", { name: "Verify" }));

      await waitFor(() => {
        expect(verifyOtp).toHaveBeenCalledTimes(2);
      });
    });
  });
});

describe("OtpForm resend code limit", () => {
  it("shows its own code-limit text when a resend answers 429, then clears it on success", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    const user = userEvent.setup();
    signInWithOtp
      .mockResolvedValueOnce({ error: { status: 429 } })
      .mockResolvedValueOnce({ error: null });
    // (resend never creates an account; asserted below)
    render(
      <OtpForm
        signIn={false}
        locale="en"
        phone="+260971234567"
        labels={{ ...otpLabels, codeLimit: "Too many codes. Wait 10 minutes." }}
        loginPath="/login"
        defaultNextPath="/en"
      />,
    );

    await act(async () => {
      await vi.advanceTimersByTimeAsync(61_000);
    });
    await user.click(screen.getByRole("button", { name: "Resend code" }));
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Too many codes. Wait 10 minutes.");
    });
    expect(screen.getByRole("alert")).not.toHaveTextContent(otpLabels.sendFailed);

    await user.click(screen.getByRole("button", { name: "Resend code" }));
    await waitFor(() => {
      expect(screen.queryByText("Too many codes. Wait 10 minutes.")).not.toBeInTheDocument();
    });
    for (const call of signInWithOtp.mock.calls) {
      expect(call[0]).toEqual({ phone: "+260971234567", options: { shouldCreateUser: false } });
    }
  });
});

describe("ResendCountdown", () => {
  it("disables resend during cooldown then re-enables", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    const onResend = vi.fn().mockResolvedValue(undefined);

    render(
      <ResendCountdown
        cooldownSeconds={3}
        onResend={onResend}
        resendLabel="Resend code"
        resendInLabel="Resend in {seconds}s"
        loadingLabel="Loading"
      />,
    );

    const button = screen.getByRole("button", { name: "Resend in 3s" });
    expect(button).toBeDisabled();

    await vi.advanceTimersByTimeAsync(3000);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Resend code" })).toBeEnabled();
    });

    await user.click(screen.getByRole("button", { name: "Resend code" }));

    await waitFor(() => {
      expect(onResend).toHaveBeenCalledTimes(1);
      expect(screen.getByRole("button", { name: "Resend in 3s" })).toBeDisabled();
    });
  });
});

describe("OtpForm resend, sign-in flow", () => {
  async function resendOnce(result: unknown, signIn = true) {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    const user = userEvent.setup();
    signInWithOtp.mockReset();
    signInWithOtp.mockResolvedValue(result);
    const view = render(
      <OtpForm
        locale="en"
        phone="+260971234567"
        labels={{ ...otpLabels, codeLimit: "Too many codes. Wait 10 minutes." }}
        loginPath="/login"
        defaultNextPath="/en"
        signIn={signIn}
      />,
    );
    await act(async () => {
      await vi.advanceTimersByTimeAsync(61_000);
    });
    await user.click(screen.getByRole("button", { name: "Resend code" }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10);
    });
    const text = view.container.textContent;
    view.unmount();
    vi.useRealTimers();
    return text;
  }

  it("a refused resend (no account) looks the same as an accepted one", async () => {
    const accepted = await resendOnce({ error: null });
    const refused = await resendOnce({ error: { status: 422, message: "nope" } });
    const hook503 = await resendOnce({
      error: { name: "AuthRetryableFetchError", status: 503, message: "x" },
    });
    expect(refused).toBe(accepted);
    expect(hook503).toBe(accepted);
  });

  it("a refused resend in the sign-up flow still shows its real error", async () => {
    const text = await resendOnce({ error: { status: 422, message: "nope" } }, false);
    expect(text).toContain(otpLabels.sendFailed);
  });

  it("a lost connection on resend shows the send-failed text", async () => {
    const text = await resendOnce({
      error: { name: "AuthRetryableFetchError", status: 0, message: "fetch failed" },
    });
    expect(text).toContain(otpLabels.sendFailed);
  });

  it("a code limit on resend keeps its own text", async () => {
    const text = await resendOnce({ error: { status: 429, message: "rate" } });
    expect(text).toContain("Too many codes. Wait 10 minutes.");
  });
});
