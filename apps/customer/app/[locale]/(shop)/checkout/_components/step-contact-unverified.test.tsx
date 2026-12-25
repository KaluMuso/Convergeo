// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const { contactRequest, patchPreferences, FakeApiError } = vi.hoisted(() => {
  class FakeApiError extends Error {
    readonly code: string;
    readonly details: Record<string, unknown>;
    constructor(code: string, details: Record<string, unknown> = {}) {
      super(code);
      this.code = code;
      this.details = details;
    }
  }
  return { contactRequest: vi.fn(), patchPreferences: vi.fn(), FakeApiError };
});

vi.mock("@vergeo/auth/browser-client-lazy", () => ({
  getBrowserClient: async () => ({ auth: { verifyOtp: vi.fn() } }),
}));

vi.mock("../../../../../lib/customer-session", () => ({
  useSession: () => ({ session: { access_token: "signed-in-token" }, loading: false }),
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
  phoneMismatch: "That number does not match your account",
  needContactPhone: "Add a number so we can call you",
  contactOnlyNote: "Only used to call you about this order",
  saveContactPhone: "Save contact number",
  whatsappOptIn: "WhatsApp updates",
  whatsappStopHint: "Reply STOP to opt out.",
} satisfies ContactStepLabels;

afterEach(() => {
  cleanup();
  contactRequest.mockReset();
  patchPreferences.mockReset();
});

describe("StepContact pilot unverified contact number", () => {
  it("offers a contact-number form (no code) when the server allows it", async () => {
    contactRequest.mockRejectedValueOnce(
      new FakeApiError("checkout.phone_required", { unverified_allowed: true }),
    );
    render(<StepContact labels={labels} onComplete={vi.fn()} />);

    await screen.findByTestId("checkout-contact-add-phone");
    expect(screen.getByText(labels.needContactPhone)).toBeInTheDocument();
    expect(screen.getByText(labels.contactOnlyNote)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: labels.saveContactPhone })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: labels.sendOtp })).not.toBeInTheDocument();
  });

  it("checks the number with the API and hands it to the shell without any code", async () => {
    contactRequest
      .mockRejectedValueOnce(
        new FakeApiError("checkout.phone_required", { unverified_allowed: true }),
      )
      .mockResolvedValueOnce({ verified: false, phone: "+260971234567", skipped: false });
    const onComplete = vi.fn();
    const user = userEvent.setup();
    render(<StepContact labels={labels} onComplete={onComplete} />);

    await screen.findByTestId("checkout-contact-add-phone");
    await user.type(screen.getByLabelText(labels.nationalNumber), "971234567");
    await user.click(screen.getByRole("button", { name: labels.saveContactPhone }));

    await waitFor(() => expect(onComplete).toHaveBeenCalledWith("+260971234567"));
    const [path, init] = contactRequest.mock.calls[1] as [string, { body: string }];
    expect(path).toBe("/checkout/steps/contact");
    expect(JSON.parse(init.body)).toEqual({ phone: "+260971234567" });
    expect(contactRequest).toHaveBeenCalledTimes(2);
    expect(patchPreferences).not.toHaveBeenCalled();
  });

  it("PATCHes WhatsApp opt-in when the buyer ticks the box before saving", async () => {
    contactRequest
      .mockRejectedValueOnce(
        new FakeApiError("checkout.phone_required", { unverified_allowed: true }),
      )
      .mockResolvedValueOnce({ verified: false, phone: "+260971234567", skipped: false });
    patchPreferences.mockResolvedValue({});
    const user = userEvent.setup();
    render(<StepContact labels={labels} onComplete={vi.fn()} />);

    await screen.findByTestId("checkout-contact-add-phone");
    await user.click(screen.getByLabelText(labels.whatsappOptIn));
    await user.type(screen.getByLabelText(labels.nationalNumber), "971234567");
    await user.click(screen.getByRole("button", { name: labels.saveContactPhone }));

    await waitFor(() =>
      expect(patchPreferences).toHaveBeenCalledWith({
        whatsapp: true,
      }),
    );
  });

  it("with WhatsApp sign-in off and no pilot path, shows the support message and no code form", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "");
    contactRequest.mockRejectedValueOnce(
      new FakeApiError("checkout.phone_required", { unverified_allowed: false }),
    );
    render(
      <StepContact
        labels={{ ...labels, codesOff: "Contact support to order." }}
        onComplete={vi.fn()}
      />,
    );

    expect(await screen.findByTestId("checkout-contact-codes-off")).toHaveTextContent(
      "Contact support to order.",
    );
    expect(screen.queryByTestId("checkout-contact-add-phone")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: labels.sendOtp })).not.toBeInTheDocument();
    vi.unstubAllEnvs();
  });

  it("today's live settings (WhatsApp sign-in off, pilot contact number on): checkout is unchanged", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "");
    contactRequest
      .mockRejectedValueOnce(
        new FakeApiError("checkout.phone_required", { unverified_allowed: true }),
      )
      .mockResolvedValueOnce({ verified: false, skipped: false });
    const onComplete = vi.fn();
    const user = userEvent.setup();
    render(
      <StepContact
        labels={{ ...labels, codesOff: "Contact support to order." }}
        onComplete={onComplete}
      />,
    );

    await screen.findByTestId("checkout-contact-add-phone");
    expect(screen.queryByTestId("checkout-contact-codes-off")).not.toBeInTheDocument();
    await user.type(screen.getByLabelText(labels.nationalNumber), "971234567");
    await user.click(screen.getByRole("button", { name: labels.saveContactPhone }));
    await waitFor(() => expect(onComplete).toHaveBeenCalled());
    vi.unstubAllEnvs();
  });

  it("keeps the code flow when the server does not allow an unverified number", async () => {
    contactRequest.mockRejectedValueOnce(
      new FakeApiError("checkout.phone_required", { unverified_allowed: false }),
    );
    render(<StepContact labels={labels} onComplete={vi.fn()} />);

    await screen.findByTestId("checkout-contact-add-phone");
    expect(screen.getByText(labels.needPhone)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: labels.sendOtp })).toBeInTheDocument();
  });

  it("shows phoneMismatch on the phone field when the API returns 422", async () => {
    contactRequest
      .mockRejectedValueOnce(
        new FakeApiError("checkout.phone_required", { unverified_allowed: true }),
      )
      .mockRejectedValueOnce(new FakeApiError("checkout.phone_mismatch", { field: "phone" }));
    const user = userEvent.setup();
    render(<StepContact labels={labels} onComplete={vi.fn()} />);

    await screen.findByTestId("checkout-contact-add-phone");
    await user.type(screen.getByLabelText(labels.nationalNumber), "971234567");
    await user.click(screen.getByRole("button", { name: labels.saveContactPhone }));

    expect(await screen.findByText(labels.phoneMismatch)).toBeInTheDocument();
    expect(screen.getByLabelText(labels.nationalNumber)).toHaveAttribute("aria-invalid", "true");
  });

  it("shows an error and does not continue when the number is refused", async () => {
    contactRequest
      .mockRejectedValueOnce(
        new FakeApiError("checkout.phone_required", { unverified_allowed: true }),
      )
      .mockRejectedValueOnce(new FakeApiError("checkout.phone_invalid"));
    const onComplete = vi.fn();
    const user = userEvent.setup();
    render(<StepContact labels={labels} onComplete={onComplete} />);

    await screen.findByTestId("checkout-contact-add-phone");
    await user.type(screen.getByLabelText(labels.nationalNumber), "971234567");
    await user.click(screen.getByRole("button", { name: labels.saveContactPhone }));

    expect(await screen.findByText(labels.invalidPhone)).toBeInTheDocument();
    expect(onComplete).not.toHaveBeenCalled();
  });
});
