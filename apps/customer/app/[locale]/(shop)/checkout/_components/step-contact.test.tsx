// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { signInWithOtp, verifyOtp, reconcileCustomerSession, contactRequest, patchPreferences } =
  vi.hoisted(() => ({
    signInWithOtp: vi.fn(),
    verifyOtp: vi.fn(),
    reconcileCustomerSession: vi.fn(),
    contactRequest: vi.fn(),
    patchPreferences: vi.fn(),
  }));

vi.mock("@vergeo/auth/browser-client-lazy", () => ({
  getBrowserClient: async () => ({
    auth: { signInWithOtp, verifyOtp },
  }),
}));

vi.mock("../../../../../lib/customer-session", () => ({
  useSession: () => ({ session: null, loading: false }),
  reconcileCustomerSession,
}));

vi.mock("@vergeo/config", () => ({
  ApiError: class ApiError extends Error {},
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

// Each test types a phone number and six OTP digits. userEvent's default per-key delay is a
// real timer, so a loaded CI runner can pass the 5s default; delay:null removes it and this
// raises the ceiling for the slow tail.
vi.setConfig({ testTimeout: 30_000 });

const labels: ContactStepLabels = {
  title: "Your contact details",
  subtitle: "Order updates",
  phoneLabel: "Mobile number",
  phoneHelp: "We will send a code",
  phonePlaceholder: "97X XXX XXX",
  countryCode: "Country code",
  nationalNumber: "Mobile number",
  sendOtp: "Send code",
  verifyOtp: "Verify & continue",
  otpAria: "Enter the 6-digit verification code",
  otpDigit: "Digit {position} of {total}",
  resend: "Resend code",
  resendIn: "Resend in {seconds}s",
  changePhone: "Change number",
  loading: "Loading",
  required: "Required",
  invalidPhone: "Invalid phone",
  sendFailed: "Send failed",
  wrongCode: "Wrong code",
  expired: "Expired",
  throttled: "Try again in {seconds} seconds",
  generic: "Something went wrong",
  skippedLoggedIn: "Already signed in",
  needPhone: "Add your phone",
  phoneTaken: "Taken",
  savePhone: "Save and continue",
  saveFailed: "Could not continue",
  whatsappOptIn: "WhatsApp updates",
  whatsappStopHint: "Reply STOP to opt out.",
};

async function submitOtp(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText(labels.nationalNumber), "971234567");
  await user.click(screen.getByRole("button", { name: labels.sendOtp }));

  // Generous timeout: under a loaded full-suite run the OTP step can take over the 1s default.
  const group = await screen.findByRole("group", { name: labels.otpAria }, { timeout: 8000 });
  const inputs = group.querySelectorAll("input");
  for (let index = 0; index < 6; index += 1) {
    await user.type(inputs[index]!, String(index + 1));
  }
}

beforeEach(() => {
  signInWithOtp.mockReset();
  verifyOtp.mockReset();
  reconcileCustomerSession.mockReset();
  contactRequest.mockReset();

  signInWithOtp.mockResolvedValue({ error: null });
  verifyOtp.mockResolvedValue({
    data: { session: { access_token: "real-session-token" } },
    error: null,
  });
  reconcileCustomerSession.mockResolvedValue({
    access_token: "real-session-token",
  });
  contactRequest.mockResolvedValue({ contact_skipped: false });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("StepContact authenticated OTP ordering", () => {
  it("signed out with WhatsApp sign-in off: shows the sign-in prompt and sends no code", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "");
    window.history.pushState({}, "", "/en/checkout");
    render(
      <StepContact
        labels={{
          ...labels,
          guestGate: {
            title: "Sign in to check out",
            body: "Your items are saved.",
            signIn: "Sign in",
            createAccount: "Create an account",
          },
        }}
        onComplete={vi.fn()}
      />,
    );

    expect(
      screen.getByRole("heading", { name: "Sign in to check out", level: 2 }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute(
      "href",
      "/en/login?next=%2Fen%2Fcheckout",
    );
    expect(screen.getByRole("link", { name: "Create an account" })).toHaveAttribute(
      "href",
      "/en/signup?next=%2Fen%2Fcheckout",
    );
    expect(screen.queryByLabelText(labels.nationalNumber)).not.toBeInTheDocument();
    expect(signInWithOtp).not.toHaveBeenCalled();
    vi.unstubAllEnvs();
  });

  it("signed out with WhatsApp sign-in on: the phone-code form is still shown", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "true");
    render(
      <StepContact
        labels={{
          ...labels,
          guestGate: {
            title: "Sign in to check out",
            body: "Your items are saved.",
            signIn: "Sign in",
            createAccount: "Create an account",
          },
        }}
        onComplete={vi.fn()}
      />,
    );
    expect(screen.getByLabelText(labels.nationalNumber)).toBeInTheDocument();
    expect(screen.queryByTestId("checkout-guest-gate")).not.toBeInTheDocument();
    vi.unstubAllEnvs();
  });

  it("offers a guest the say-Hi link and a way back to checkout through email or Google", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "true");
    vi.stubEnv("NEXT_PUBLIC_WHATSAPP_SENDER", "+260900000001");
    window.history.pushState({}, "", "/fr/checkout");
    const user = userEvent.setup({ delay: null });
    render(
      <StepContact
        labels={{
          ...labels,
          sayHiHint: "No code yet?",
          sayHiLink: "Say Hi",
          otherSignIn: "Use email or Google",
        }}
        onComplete={vi.fn()}
      />,
    );
    await user.type(screen.getByLabelText(labels.nationalNumber), "971234567");
    await user.click(screen.getByRole("button", { name: labels.sendOtp }));
    expect(await screen.findByRole("link", { name: "Use email or Google" })).toHaveAttribute(
      "href",
      "/fr/login?next=%2Ffr%2Fcheckout",
    );
    expect(screen.getByRole("link", { name: "Say Hi" })).toBeInTheDocument();
    vi.unstubAllEnvs();
    window.history.pushState({}, "", "/");
  });

  it("never creates an account: the first send passes shouldCreateUser false", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "true");
    const user = userEvent.setup({ delay: null });
    render(<StepContact labels={labels} onComplete={vi.fn()} />);
    await user.type(screen.getByLabelText(labels.nationalNumber), "971234567");
    await user.click(screen.getByRole("button", { name: labels.sendOtp }));
    await screen.findByRole("group", { name: labels.otpAria });
    expect(signInWithOtp).toHaveBeenCalledWith(
      expect.objectContaining({ options: { shouldCreateUser: false } }),
    );
    vi.unstubAllEnvs();
  });

  it("never creates an account: resend passes shouldCreateUser false", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "true");
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    const user = userEvent.setup({ delay: null, advanceTimers: vi.advanceTimersByTime });
    render(<StepContact labels={labels} onComplete={vi.fn()} />);
    await user.type(screen.getByLabelText(labels.nationalNumber), "971234567");
    await user.click(screen.getByRole("button", { name: labels.sendOtp }));
    await screen.findByRole("group", { name: labels.otpAria });
    await act(async () => {
      vi.advanceTimersByTime(120_000);
    });
    await user.click(screen.getByRole("button", { name: labels.resend }));
    expect(signInWithOtp).toHaveBeenCalledTimes(2);
    expect(signInWithOtp).toHaveBeenLastCalledWith(
      expect.objectContaining({ options: { shouldCreateUser: false } }),
    );
    vi.useRealTimers();
    vi.unstubAllEnvs();
  });

  it("a refused number and an accepted number see the same screen, after send and after resend", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "true");
    window.history.pushState({}, "", "/en/checkout");
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    const guestLabels = {
      ...labels,
      codeIfAccount: "If this number has an account, we sent a code on WhatsApp.",
      guestGate: {
        title: "Sign in to check out",
        body: "Your items are saved.",
        signIn: "Sign in",
        createAccount: "Create an account",
      },
    };
    async function run(result: unknown) {
      signInWithOtp.mockReset();
      signInWithOtp.mockResolvedValue(result);
      const user = userEvent.setup({ delay: null, advanceTimers: vi.advanceTimersByTime });
      const view = render(<StepContact labels={guestLabels} onComplete={vi.fn()} />);
      await user.type(screen.getByLabelText(labels.nationalNumber), "971234567");
      await user.click(screen.getByRole("button", { name: labels.sendOtp }));
      await screen.findByRole("group", { name: labels.otpAria });
      const afterSend = view.container.textContent;
      const linksAfterSend = screen.getAllByRole("link").map((a) => a.getAttribute("href"));
      await act(async () => {
        vi.advanceTimersByTime(120_000);
      });
      await user.click(screen.getByRole("button", { name: labels.resend }));
      // The send finishes after the click returns. Read the screen only once the
      // countdown has started again, not part way there.
      await screen.findByRole("button", { name: labels.resendIn.replace("{seconds}", "60") });
      const afterResend = view.container.textContent;
      view.unmount();
      return { afterSend, linksAfterSend, afterResend };
    }
    const accepted = await run({ error: null });
    const refused = await run({ error: { message: "Signups not allowed for otp", status: 422 } });
    // A 503 from the send hook (allowlist, cap) carries the retryable name too: it must look the same.
    const hook503 = await run({
      error: { name: "AuthRetryableFetchError", message: "unavailable", status: 503 },
    });
    expect(hook503.afterSend).toBe(accepted.afterSend);
    expect(hook503.linksAfterSend).toEqual(accepted.linksAfterSend);
    expect(hook503.afterResend).toBe(accepted.afterResend);
    expect(refused.afterSend).toContain("If this number has an account");
    expect(refused.afterSend).toBe(accepted.afterSend);
    expect(refused.linksAfterSend).toEqual(accepted.linksAfterSend);
    expect(refused.linksAfterSend).toContain("/en/signup?next=%2Fen%2Fcheckout");
    expect(refused.afterResend).toBe(accepted.afterResend);
    vi.useRealTimers();
    vi.unstubAllEnvs();
    window.history.pushState({}, "", "/");
  });

  it("being offline keeps its own message and stays on the phone form", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "true");
    signInWithOtp.mockResolvedValue({
      error: { name: "AuthRetryableFetchError", status: 0, message: "fetch failed" },
    });
    const user = userEvent.setup({ delay: null });
    render(
      <StepContact
        labels={{ ...labels, codeIfAccount: "If this number has an account." }}
        onComplete={vi.fn()}
      />,
    );
    await user.type(screen.getByLabelText(labels.nationalNumber), "971234567");
    await user.click(screen.getByRole("button", { name: labels.sendOtp }));
    expect(await screen.findByText(labels.sendFailed)).toBeInTheDocument();
    expect(screen.queryByTestId("checkout-code-if-account")).not.toBeInTheDocument();
    vi.unstubAllEnvs();
  });

  it("a code limit still says so and stays on the phone form", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "true");
    signInWithOtp.mockResolvedValue({ error: { message: "rate limit", status: 429 } });
    const user = userEvent.setup({ delay: null });
    render(
      <StepContact
        labels={{ ...labels, codeIfAccount: "If this number has an account, we sent a code." }}
        onComplete={vi.fn()}
      />,
    );
    await user.type(screen.getByLabelText(labels.nationalNumber), "971234567");
    await user.click(screen.getByRole("button", { name: labels.sendOtp }));
    expect(await screen.findByText(labels.sendFailed)).toBeInTheDocument();
    expect(screen.queryByTestId("checkout-code-if-account")).not.toBeInTheDocument();
    vi.unstubAllEnvs();
  });

  it("orders verify, cart merge, contact persistence, then Fulfilment", async () => {
    const events: string[] = [];
    verifyOtp.mockImplementation(async () => {
      events.push("verifyOtp");
      return {
        data: { session: { access_token: "real-session-token" } },
        error: null,
      };
    });
    reconcileCustomerSession.mockImplementation(async () => {
      events.push("cart merge");
      return { access_token: "real-session-token" };
    });
    contactRequest.mockImplementation(async () => {
      events.push("contact POST");
      return { contact_skipped: false };
    });
    const onComplete = vi.fn(() => events.push("onComplete"));
    const user = userEvent.setup({ delay: null });

    render(<StepContact labels={labels} onComplete={onComplete} />);
    await submitOtp(user);

    await waitFor(() => expect(onComplete).toHaveBeenCalledOnce());
    expect(events).toEqual(["verifyOtp", "cart merge", "contact POST", "onComplete"]);
    expect(reconcileCustomerSession).toHaveBeenCalledWith(
      expect.objectContaining({ access_token: "real-session-token" }),
      false,
    );
    expect(contactRequest).toHaveBeenCalledWith("/checkout/steps/contact", {
      method: "POST",
      body: JSON.stringify({ phone: "+260971234567" }),
    });
  });

  it("fails closed on merge and retries post-auth work without resubmitting the spent OTP", async () => {
    reconcileCustomerSession
      .mockRejectedValueOnce(new Error("merge failed"))
      .mockResolvedValueOnce({ access_token: "real-session-token" });
    const onComplete = vi.fn();
    const user = userEvent.setup({ delay: null });

    render(<StepContact labels={labels} onComplete={onComplete} />);
    await submitOtp(user);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(labels.generic);
    });
    expect(verifyOtp).toHaveBeenCalledOnce();
    expect(contactRequest).not.toHaveBeenCalled();
    expect(onComplete).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: labels.verifyOtp }));

    await waitFor(() => expect(onComplete).toHaveBeenCalledOnce());
    expect(verifyOtp).toHaveBeenCalledOnce();
    expect(reconcileCustomerSession).toHaveBeenNthCalledWith(
      2,
      expect.objectContaining({ access_token: "real-session-token" }),
      true,
    );
    expect(contactRequest).toHaveBeenCalledOnce();
  });
});

it("does not resume accepted OTP work after the contact surface unmounts", async () => {
  let finish!: (value: unknown) => void;
  verifyOtp.mockReturnValue(
    new Promise((resolve) => {
      finish = resolve;
    }),
  );
  const onComplete = vi.fn();
  const user = userEvent.setup({ delay: null });
  const view = render(<StepContact labels={labels} onComplete={onComplete} />);
  await submitOtp(user);
  expect(verifyOtp).toHaveBeenCalledOnce();
  view.unmount();
  await act(async () =>
    finish({
      data: { session: { access_token: "old-session-token" } },
      error: null,
    }),
  );
  expect(reconcileCustomerSession).not.toHaveBeenCalled();
  expect(contactRequest).not.toHaveBeenCalled();
  expect(onComplete).not.toHaveBeenCalled();
});
