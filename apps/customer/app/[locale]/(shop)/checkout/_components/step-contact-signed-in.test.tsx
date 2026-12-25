// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const { contactRequest, patchPreferences, FakeApiError, verifyOtp } = vi.hoisted(() => {
  class FakeApiError extends Error {
    readonly code: string;
    readonly details: Record<string, unknown>;
    constructor(code: string, details: Record<string, unknown> = {}) {
      super(code);
      this.code = code;
      this.details = details;
    }
  }
  return {
    contactRequest: vi.fn(),
    patchPreferences: vi.fn(),
    FakeApiError,
    updateUser: vi.fn(),
    verifyOtp: vi.fn(),
  };
});

vi.mock("@vergeo/auth/browser-client-lazy", () => ({
  getBrowserClient: async () => ({ auth: { verifyOtp } }),
}));

vi.mock("../../../../../lib/customer-session", () => ({
  useSession: () => ({
    session: { access_token: "signed-in-token" },
    loading: false,
  }),
  reconcileCustomerSession: vi.fn(),
}));

vi.mock("@vergeo/config", () => ({
  ApiError: FakeApiError,
  createApiClient: () => ({ request: contactRequest }),
}));

vi.mock("../../../account/_components/account-api", () => ({
  createAccountApiClient: () => ({ patchPreferences }),
  patchWhatsappOptInIfTicked: async (
    patch: (body: { whatsapp: boolean }) => Promise<unknown>,
    ticked: boolean,
  ) => {
    if (ticked) await patch({ whatsapp: true });
  },
}));

import { StepContact, type ContactStepLabels } from "./step-contact";

const labels = {
  title: "Your contact details",
  subtitle: "Order updates",
  phoneLabel: "Phone number",
  phoneHelp: "Help",
  phonePlaceholder: "97X XXX XXX",
  countryCode: "Country code",
  nationalNumber: "Mobile number",
  sendOtp: "Send code",
  verifyOtp: "Verify",
  otpAria: "Code",
  otpDigit: "Digit {position} of {total}",
  resend: "Resend",
  resendIn: "Resend in {seconds}s",
  changePhone: "Change",
  loading: "Loading",
  required: "Required",
  invalidPhone: "Invalid phone",
  sendFailed: "Send failed",
  wrongCode: "Wrong code",
  expired: "Expired",
  throttled: "Wait {seconds}",
  generic: "Something went wrong",
  skippedLoggedIn: "Using your account phone number",
  needPhone: "Add your phone",
  savePhone: "Save and continue",
  saveFailed: "Could not continue",
  phoneTaken: "That number is linked to another account",
  whatsappOptIn: "WhatsApp updates",
  whatsappStopHint: "Reply STOP to opt out.",
} satisfies ContactStepLabels;

afterEach(async () => {
  // A finished step moves focus on the next frame. Let that happen here, or it
  // takes focus from the next test while it is typing the phone number.
  await new Promise((resolve) => requestAnimationFrame(resolve));
  cleanup();
  contactRequest.mockReset();
  verifyOtp.mockReset();
  vi.unstubAllEnvs();
});

describe("StepContact signed-in buyer", () => {
  it("skips straight on when the profile already has a phone", async () => {
    contactRequest.mockResolvedValue({ verified: true, skipped: true });
    const onComplete = vi.fn();
    render(<StepContact labels={labels} onComplete={onComplete} />);
    await waitFor(() => expect(onComplete).toHaveBeenCalledOnce());
  });

  it("verifies a phone by OTP for an email-only account, then continues without sending a number", async () => {
    contactRequest
      .mockRejectedValueOnce(new FakeApiError("checkout.phone_required"))
      .mockResolvedValueOnce({ sent: true, phone: "+260971234567" })
      .mockResolvedValueOnce({ verified: true, skipped: false });
    verifyOtp.mockResolvedValue({ error: null });
    const onComplete = vi.fn();
    const user = userEvent.setup();
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "true");
    vi.stubEnv("NEXT_PUBLIC_WHATSAPP_SENDER", "+260900000001");
    render(
      <StepContact
        labels={{
          ...labels,
          sayHiHint: "Code not arriving?",
          sayHiLink: "Say Hi",
          otherSignIn: "Use email or Google",
        }}
        onComplete={onComplete}
      />,
    );

    await screen.findByTestId("checkout-contact-add-phone");
    expect(onComplete).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: labels.sendOtp }));
    expect(screen.getByText(labels.required)).toBeInTheDocument();
    expect(contactRequest).toHaveBeenCalledTimes(1);

    await user.type(screen.getByLabelText(labels.nationalNumber), "971234567");
    await user.click(screen.getByRole("button", { name: labels.sendOtp }));
    await screen.findByTestId("checkout-contact-verify-phone");
    expect(screen.getByRole("link", { name: "Say Hi" })).toBeInTheDocument();
    // Already signed in with email or Google, so no "other sign-in" link here.
    expect(screen.queryByRole("link", { name: "Use email or Google" })).not.toBeInTheDocument();
    const [otpPath, otpInit] = contactRequest.mock.calls[1] as [string, { body: string }];
    expect(otpPath).toBe("/checkout/steps/contact/phone-otp");
    expect(JSON.parse(otpInit.body)).toEqual({ phone: "+260971234567" });
    expect(onComplete).not.toHaveBeenCalled();

    await user.click(screen.getAllByRole("textbox")[0]!);
    await user.keyboard("123456");

    await waitFor(() => expect(onComplete).toHaveBeenCalledOnce());
    expect(verifyOtp).toHaveBeenCalledWith({
      phone: "+260971234567",
      token: "123456",
      type: "phone_change",
    });
    const [contactPath, init] = contactRequest.mock.calls[2] as [string, { body: string }];
    expect(contactPath).toBe("/checkout/steps/contact");
    expect(JSON.parse(init.body)).toEqual({});
  });

  it("shows a message when resending the code fails, and clears it on the next resend", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    contactRequest
      .mockRejectedValueOnce(new FakeApiError("checkout.phone_required"))
      .mockResolvedValueOnce({ sent: true, phone: "+260971234567" })
      .mockRejectedValueOnce(new FakeApiError("rate_limited", {}))
      .mockResolvedValueOnce({ sent: true, phone: "+260971234567" });
    const user = userEvent.setup();
    render(
      <StepContact
        labels={{ ...labels, codeLimit: "Too many codes. Wait 10 minutes." }}
        onComplete={vi.fn()}
      />,
    );

    await screen.findByTestId("checkout-contact-add-phone");
    await user.type(screen.getByLabelText(labels.nationalNumber), "971234567");
    await user.click(screen.getByRole("button", { name: labels.sendOtp }));
    await screen.findByTestId("checkout-contact-verify-phone");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(61_000);
    });
    await user.click(screen.getByRole("button", { name: labels.resend }));
    expect(await screen.findByText("Too many codes. Wait 10 minutes.")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: labels.resend }));
    await waitFor(() => {
      expect(screen.queryByText("Too many codes. Wait 10 minutes.")).not.toBeInTheDocument();
    });
    vi.useRealTimers();
  });

  it("does not continue when the code is wrong", async () => {
    contactRequest
      .mockRejectedValueOnce(new FakeApiError("checkout.phone_required"))
      .mockResolvedValueOnce({ sent: true, phone: "+260971234567" });
    verifyOtp.mockResolvedValue({
      error: {
        status: 400,
        code: "otp_expired",
        message: "Token has expired or is invalid",
      },
    });
    const onComplete = vi.fn();
    const user = userEvent.setup();
    render(<StepContact labels={labels} onComplete={onComplete} />);

    await screen.findByTestId("checkout-contact-add-phone");
    await user.type(screen.getByLabelText(labels.nationalNumber), "971234567");
    await user.click(screen.getByRole("button", { name: labels.sendOtp }));
    await screen.findByTestId("checkout-contact-verify-phone");
    await user.click(screen.getAllByRole("textbox")[0]!);
    await user.keyboard("123456");

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(onComplete).not.toHaveBeenCalled();
    expect(contactRequest).toHaveBeenCalledTimes(2);
  });

  it("says so clearly when the number belongs to another account", async () => {
    contactRequest
      .mockRejectedValueOnce(new FakeApiError("checkout.phone_required"))
      .mockRejectedValueOnce(new FakeApiError("checkout.phone_taken"));
    const user = userEvent.setup();
    render(<StepContact labels={labels} onComplete={vi.fn()} />);

    await screen.findByTestId("checkout-contact-add-phone");
    await user.type(screen.getByLabelText(labels.nationalNumber), "971234567");
    await user.click(screen.getByRole("button", { name: labels.sendOtp }));
    expect(await screen.findByText(labels.phoneTaken)).toBeInTheDocument();
    expect(screen.queryByTestId("checkout-contact-verify-phone")).not.toBeInTheDocument();
  });

  it("shows the wait time when code requests are rate limited", async () => {
    contactRequest
      .mockRejectedValueOnce(new FakeApiError("checkout.phone_required"))
      .mockRejectedValueOnce(new FakeApiError("rate_limited", { retry_after: 42 }));
    const user = userEvent.setup();
    render(<StepContact labels={labels} onComplete={vi.fn()} />);

    await screen.findByTestId("checkout-contact-add-phone");
    await user.type(screen.getByLabelText(labels.nationalNumber), "971234567");
    await user.click(screen.getByRole("button", { name: labels.sendOtp }));
    expect(await screen.findByText("Wait 42")).toBeInTheDocument();
  });

  it("shows a send error and no code field when the SMS cannot be sent", async () => {
    contactRequest
      .mockRejectedValueOnce(new FakeApiError("checkout.phone_required"))
      .mockRejectedValueOnce(new FakeApiError("checkout.phone_otp_failed"));
    const user = userEvent.setup();
    render(<StepContact labels={labels} onComplete={vi.fn()} />);

    await screen.findByTestId("checkout-contact-add-phone");
    await user.type(screen.getByLabelText(labels.nationalNumber), "971234567");
    await user.click(screen.getByRole("button", { name: labels.sendOtp }));
    expect(await screen.findByText(labels.sendFailed)).toBeInTheDocument();
    expect(screen.queryByTestId("checkout-contact-verify-phone")).not.toBeInTheDocument();
  });

  it("shows an error with a retry button when the request fails for another reason", async () => {
    contactRequest
      .mockRejectedValueOnce(new Error("network"))
      .mockResolvedValueOnce({ verified: true, skipped: true });
    const onComplete = vi.fn();
    const user = userEvent.setup();
    render(<StepContact labels={labels} onComplete={onComplete} />);

    expect(await screen.findByRole("alert")).toHaveTextContent(labels.saveFailed);
    await user.click(screen.getByRole("button", { name: labels.savePhone }));
    await waitFor(() => expect(onComplete).toHaveBeenCalledOnce());
  });
});
