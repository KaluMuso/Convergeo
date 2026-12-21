// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const { request, refresh, verifyOtp, FakeApiError } = vi.hoisted(() => {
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
    request: vi.fn(),
    refresh: vi.fn(),
    verifyOtp: vi.fn(),
    FakeApiError,
  };
});

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));
vi.mock("@vergeo/auth/browser-client-lazy", () => ({
  getBrowserClient: async () => ({ auth: { verifyOtp } }),
}));
vi.mock("@vergeo/config", () => ({
  ApiError: FakeApiError,
  createApiClient: () => ({ request }),
}));
vi.mock("../../../../lib/api-base-url", () => ({
  getApiBaseUrl: () => "http://api",
}));

import { ProfilePhone, type ProfilePhoneLabels } from "./profile-phone";

const labels: ProfilePhoneLabels = {
  phoneLabel: "Phone number",
  phoneHelp: "Verified",
  phoneAddHelp: "Add one",
  phoneAdd: "Add phone number",
  phoneChange: "Change phone number",
  phoneCancel: "Cancel",
  phoneCountryCode: "Country code",
  phoneNational: "Mobile number",
  phonePlaceholder: "97X XXX XXX",
  phoneSendOtp: "Send me a code",
  phoneVerifyOtp: "Check code and save",
  phoneOtpAria: "Code",
  phoneOtpDigit: "Digit {position} of {total}",
  phoneResend: "Resend",
  phoneResendIn: "Resend in {seconds}s",
  phoneLoading: "Loading",
  phoneRequired: "Required",
  phoneInvalid: "Invalid",
  phoneTaken: "Taken",
  phoneSendFailed: "Send failed",
  phoneSmsUnavailable: "SMS unavailable",
  phoneWrongCode: "Wrong code",
  phoneExpired: "Expired",
  phoneThrottled: "Wait {seconds}",
  phoneGeneric: "Generic",
  phoneSaved: "Saved",
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

async function startAdd(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole("button", { name: "Add phone number" }));
  await user.type(screen.getByLabelText("Mobile number"), "971234567");
  await user.click(screen.getByRole("button", { name: "Send me a code" }));
}

describe("ProfilePhone", () => {
  it("lets an email customer with no phone add one", () => {
    render(<ProfilePhone accessToken="t" currentPhone={null} labels={labels} />);
    expect(screen.getByText("Add one")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add phone number" })).toBeInTheDocument();
  });

  it("offers Change when a verified phone already exists", () => {
    render(<ProfilePhone accessToken="t" currentPhone="+260971234567" labels={labels} />);
    expect(screen.getByRole("button", { name: "Change phone number" })).toBeInTheDocument();
  });

  it("rejects an invalid number without calling the API", async () => {
    const user = userEvent.setup();
    render(<ProfilePhone accessToken="t" currentPhone={null} labels={labels} />);
    await user.click(screen.getByRole("button", { name: "Add phone number" }));
    await user.type(screen.getByLabelText("Mobile number"), "123");
    await user.click(screen.getByRole("button", { name: "Send me a code" }));
    expect(await screen.findByText("Invalid")).toBeInTheDocument();
    expect(request).not.toHaveBeenCalled();
  });

  it("shows a clear message when text codes are not available (SMS off)", async () => {
    request.mockRejectedValueOnce(new FakeApiError("checkout.phone_otp_failed"));
    const user = userEvent.setup();
    render(<ProfilePhone accessToken="t" currentPhone={null} labels={labels} />);
    await startAdd(user);
    expect(await screen.findByText("SMS unavailable")).toBeInTheDocument();
    expect(verifyOtp).not.toHaveBeenCalled();
  });

  it("maps a number already used by another account", async () => {
    request.mockRejectedValueOnce(new FakeApiError("checkout.phone_taken"));
    const user = userEvent.setup();
    render(<ProfilePhone accessToken="t" currentPhone={null} labels={labels} />);
    await startAdd(user);
    expect(await screen.findByText("Taken")).toBeInTheDocument();
  });

  it("stores nothing when the code is wrong", async () => {
    request.mockResolvedValueOnce({});
    verifyOtp.mockResolvedValueOnce({
      error: { message: "Token has expired or is invalid" },
    });
    const user = userEvent.setup();
    render(<ProfilePhone accessToken="t" currentPhone={null} labels={labels} />);
    await startAdd(user);
    await screen.findByTestId("profile-phone-otp");
    await user.click(screen.getAllByRole("textbox")[0]!);
    await user.keyboard("123456");
    await waitFor(() => expect(verifyOtp).toHaveBeenCalledTimes(1));
    expect(request).toHaveBeenCalledTimes(1); // only the OTP send, never /steps/contact
    expect(refresh).not.toHaveBeenCalled();
  });

  it("verifies with phone_change then stores the confirmed number", async () => {
    request.mockResolvedValue({});
    verifyOtp.mockResolvedValueOnce({ error: null });
    const user = userEvent.setup();
    render(<ProfilePhone accessToken="t" currentPhone={null} labels={labels} />);
    await startAdd(user);
    await screen.findByTestId("profile-phone-otp");
    await user.click(screen.getAllByRole("textbox")[0]!);
    await user.keyboard("123456");
    await waitFor(() => expect(refresh).toHaveBeenCalled());
    expect(verifyOtp).toHaveBeenCalledWith({
      phone: "+260971234567",
      token: "123456",
      type: "phone_change",
    });
    expect(request).toHaveBeenLastCalledWith("/checkout/steps/contact", {
      method: "POST",
      body: "{}",
    });
    expect(await screen.findByText("Saved")).toBeInTheDocument();
  });

  it("shows an error when resending the code fails", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      request.mockResolvedValueOnce({});
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      render(<ProfilePhone accessToken="t" currentPhone={null} labels={labels} />);
      await startAdd(user);
      await screen.findByTestId("profile-phone-otp");
      await vi.advanceTimersByTimeAsync(120_000);
      request.mockRejectedValueOnce(new FakeApiError("checkout.phone_otp_failed"));
      await user.click(await screen.findByRole("button", { name: "Resend" }));
      expect(await screen.findByText("SMS unavailable")).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("retries only the profile sync when it failed after the code was accepted", async () => {
    request.mockResolvedValueOnce({}); // send code
    request.mockRejectedValueOnce(new Error("api down")); // first sync
    request.mockResolvedValueOnce({}); // retry sync
    verifyOtp.mockResolvedValue({ error: null });
    const user = userEvent.setup();
    render(<ProfilePhone accessToken="t" currentPhone={null} labels={labels} />);
    await startAdd(user);
    await screen.findByTestId("profile-phone-otp");
    await user.click(screen.getAllByRole("textbox")[0]!);
    await user.keyboard("123456");
    expect(await screen.findByText("Generic")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Check code and save" }));
    await waitFor(() => expect(refresh).toHaveBeenCalled());
    expect(verifyOtp).toHaveBeenCalledTimes(1);
    expect(request).toHaveBeenCalledTimes(3);
  });
});
