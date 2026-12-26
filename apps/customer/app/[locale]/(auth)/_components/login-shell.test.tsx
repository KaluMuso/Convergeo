// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const signInWithOtp = vi.fn(async () => ({ error: null }));
const exchangeCodeForSession = vi.fn();

const getBrowserClient = vi.hoisted(() => vi.fn());
getBrowserClient.mockImplementation(async () => ({
  auth: {
    signInWithOtp,
    verifyOtp: vi.fn(),
    exchangeCodeForSession,
    getSession: vi.fn(),
    signInWithPassword: vi.fn(),
    signUp: vi.fn(),
  },
}));

vi.mock("@vergeo/auth/browser-client-lazy", () => ({ getBrowserClient }));

vi.mock("../../account/_components/account-api", () => ({
  createAccountApiClient: () => ({ getPreferences: vi.fn() }),
}));

const push = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, refresh: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  window.history.replaceState({}, "", "/en/login");
});

import { AuthLoginShell, AuthSignupShell, type AuthLoginLabels } from "./login-shell";

const labels: AuthLoginLabels = {
  title: "Sign in",
  subtitle: "Welcome back",
  phone: {
    countryCode: "Country code",
    nationalNumber: "Phone number",
    phoneLabel: "WhatsApp number",
    phoneHelp: "We will send a code on WhatsApp. No code?",
    phonePlaceholder: "97 123 4567",
    submit: "Continue with phone",
    loading: "Loading",
    required: "Required",
    invalidPhone: "Invalid phone",
    sendFailed: "Send failed",
    throttled: "Try again in {seconds} seconds",
  },
  email: {
    emailLabel: "Email address",
    passwordLabel: "Password",
    submit: "Sign in with email",
    loading: "Loading",
    required: "Required",
    invalidEmail: "Invalid email",
    invalidPassword: "Invalid password",
    generic: "Generic error",
    throttled: "Try again in {seconds} seconds",
    invalidCredentials: "Invalid credentials",
    emailNotConfirmed: "Email not confirmed",
    alreadyRegistered: "Already registered",
    forgotPassword: "Forgot password?",
  },
  divider: "or",
  emailToggle: "Use email instead",
  phoneToggle: "Continue with WhatsApp",
  google: "Continue with Google",
  googleLoading: "Signing in with Google",
  genericError: "Something went wrong",
};

describe("OAuth callback code is exchanged once", () => {
  it("does not spend a callback code after the page unmounts during client loading", async () => {
    window.history.replaceState({}, "", "/en/login?code=unused-code");
    const client = await getBrowserClient();
    let release!: () => void;
    const pending = new Promise<void>((resolve) => {
      release = resolve;
    });
    getBrowserClient.mockImplementationOnce(async () => {
      await pending;
      return client;
    });

    const view = render(
      <AuthLoginShell locale="en" variant="vendor" labels={labels} defaultNextPath="/en" />,
    );
    view.unmount();
    await act(async () => release());

    expect(exchangeCodeForSession).not.toHaveBeenCalled();
  });

  it("navigates a successful vendor callback once under Strict Mode", async () => {
    window.history.replaceState({}, "", "/en/login?code=vendor-code");
    exchangeCodeForSession.mockResolvedValue({ error: null });

    render(
      <React.StrictMode>
        <AuthLoginShell
          locale="en"
          variant="vendor"
          labels={labels}
          defaultNextPath="/en"
          nextParam="/en/services"
          showSignupLink={false}
        />
      </React.StrictMode>,
    );

    await waitFor(() => expect(push).toHaveBeenCalledExactlyOnceWith("/en/services"));
    expect(exchangeCodeForSession).toHaveBeenCalledExactlyOnceWith("vendor-code");
  });

  it.each(["login", "signup"])("%s callback survives Strict Mode effect replay", async (page) => {
    window.history.replaceState({}, "", `/en/${page}?code=single-use-code`);
    exchangeCodeForSession.mockResolvedValue({
      error: new Error("expired code"),
    });

    render(
      <React.StrictMode>
        {page === "login" ? (
          <AuthLoginShell locale="en" variant="customer" labels={labels} defaultNextPath="/en" />
        ) : (
          <AuthSignupShell
            locale="en"
            labels={{
              ...labels,
              loginPrompt: "Have an account?",
              loginLink: "Sign in",
            }}
            defaultNextPath="/en"
          />
        )}
      </React.StrictMode>,
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(labels.genericError);
    expect(exchangeCodeForSession).toHaveBeenCalledExactlyOnceWith("single-use-code");
  });
});

/**
 * D25/PR-D: the shared shell is the ONE decision point for whether phone OTP
 * is offered per portal (`apps/vendor` and `apps/admin` both render this
 * exact component through cross-app imports — see their login `page.tsx`).
 * These cases pin each portal's contract so a future default/prop change in
 * this file cannot silently re-disable — or accidentally enable — phone
 * login on a portal without a test failing here first.
 */
describe("AuthLoginShell — per-portal phone/email contract", () => {
  // Phone-first behaviour applies once SMS OTP is switched on.
  beforeEach(() => {
    window.localStorage.clear();
    window.history.replaceState({}, "", "/en/login");
    process.env.NEXT_PUBLIC_PHONE_OTP_ENABLED = "true";
  });
  afterEach(() => {
    delete process.env.NEXT_PUBLIC_PHONE_OTP_ENABLED;
  });

  it("vendor: phone form renders by default and email/password stays reachable via toggle", async () => {
    const user = userEvent.setup();
    render(
      <AuthLoginShell
        locale="en"
        variant="vendor"
        labels={labels}
        defaultNextPath="/en"
        showSignupLink={false}
        phoneOtpEnabled
      />,
    );

    // Default method is phone — this is the regression the vendor login page
    // previously failed: phoneEnabled={false} rendered EmailForm only.
    expect(screen.getByRole("textbox", { name: /phone|mobile|whatsapp/i })).toBeInTheDocument();
    expect(screen.queryByLabelText(/email address/i)).not.toBeInTheDocument();

    const help = screen.getByText("We will send a code on WhatsApp. No code?").closest("p");
    expect(help).not.toBeNull();
    const toggle = within(help as HTMLElement).getByRole("button", { name: "Use email instead" });
    await user.click(toggle);

    expect(screen.getByLabelText(/email address/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/^password/i)).toBeInTheDocument();
    expect(
      screen.queryByRole("textbox", { name: /phone|mobile|whatsapp/i }),
    ).not.toBeInTheDocument();

    // And back to phone — the email/password path never disappears from the UI.
    await user.click(screen.getByRole("button", { name: "Continue with WhatsApp" }));
    expect(screen.getByRole("textbox", { name: /phone|mobile|whatsapp/i })).toBeInTheDocument();
  });

  it("vendor: SMS help exposes a wired email control (not inert duplicate copy)", async () => {
    const user = userEvent.setup();
    render(
      <AuthLoginShell
        locale="en"
        variant="vendor"
        labels={labels}
        defaultNextPath="/en"
        showSignupLink={false}
        phoneOtpEnabled
      />,
    );

    const help = screen.getByText("We will send a code on WhatsApp. No code?").closest("p");
    expect(
      within(help as HTMLElement).getByRole("button", { name: "Use email instead" }),
    ).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Use email instead" })).toHaveLength(1);

    await user.click(screen.getByRole("button", { name: "Use email instead" }));
    expect(screen.getByLabelText(/email address/i)).toBeInTheDocument();
  });

  it("admin: phone authentication remains disabled — email/password only, no toggle", () => {
    render(
      <AuthLoginShell
        locale="en"
        variant="admin"
        labels={labels}
        defaultNextPath="/en"
        showSignupLink={false}
        phoneEnabled={false}
      />,
    );

    expect(screen.getByLabelText(/email address/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/^password/i)).toBeInTheDocument();
    expect(
      screen.queryByRole("textbox", { name: /phone|mobile|whatsapp/i }),
    ).not.toBeInTheDocument();
    // No method toggle at all when phone is disabled — nothing to switch between.
    expect(
      screen.queryByRole("button", { name: /use (email|phone) instead/i }),
    ).not.toBeInTheDocument();
  });

  it("customer: existing default behavior unchanged — phone first, toggle to email", () => {
    render(
      <AuthLoginShell
        locale="en"
        variant="customer"
        labels={labels}
        defaultNextPath="/en"
        phoneOtpEnabled
      />,
    );

    expect(screen.getByRole("textbox", { name: /phone|mobile|whatsapp/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Use email instead" })).toBeInTheDocument();
  });
});

/**
 * Run #70: the vendor portal imports this exact shell (apps/vendor's login
 * page.tsx), and its middleware bounces protected routes to
 * `/{locale}/login?next=…`. The shell forwarded `nextParam` to EmailForm and
 * GoogleButton but not to PhoneForm, so the phone leg — the ONLY leg the
 * vendor portal's E2E journey uses — lost the destination between /login and
 * /otp. These cases pin the wiring for both portals that render phone login.
 */
describe("AuthLoginShell — next destination survives the phone OTP leg", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.history.replaceState({}, "", "/en/login");
    process.env.NEXT_PUBLIC_PHONE_OTP_ENABLED = "true";
  });
  afterEach(() => {
    delete process.env.NEXT_PUBLIC_PHONE_OTP_ENABLED;
  });

  it("vendor: the shell's nextParam reaches the OTP URL PhoneForm builds", async () => {
    const user = userEvent.setup();
    render(
      <AuthLoginShell
        locale="en"
        variant="vendor"
        labels={labels}
        defaultNextPath="/en"
        nextParam="/en/services"
        showSignupLink={false}
      />,
    );

    await user.type(screen.getByLabelText("Phone number"), "971234567");
    await user.click(screen.getByRole("button", { name: "Continue with phone" }));

    await waitFor(() => {
      expect(push).toHaveBeenCalledWith(
        "/en/otp?phone=%2B260971234567&flow=signin&next=%2Fen%2Fservices",
      );
    });
  });

  it("customer: the same wiring holds on the customer portal", async () => {
    const user = userEvent.setup();
    render(
      <AuthLoginShell
        locale="en"
        variant="customer"
        labels={labels}
        defaultNextPath="/en"
        nextParam="/en/account/orders"
      />,
    );

    await user.type(screen.getByLabelText("Phone number"), "971234567");
    await user.click(screen.getByRole("button", { name: "Continue with phone" }));

    await waitFor(() => {
      expect(push).toHaveBeenCalledWith(
        "/en/otp?phone=%2B260971234567&flow=signin&next=%2Fen%2Faccount%2Forders",
      );
    });
  });

  it("no next param: the OTP URL is unchanged from the previous behavior", async () => {
    const user = userEvent.setup();
    render(
      <AuthLoginShell
        locale="en"
        variant="vendor"
        labels={labels}
        defaultNextPath="/en"
        showSignupLink={false}
      />,
    );

    await user.type(screen.getByLabelText("Phone number"), "971234567");
    await user.click(screen.getByRole("button", { name: "Continue with phone" }));

    await waitFor(() => {
      expect(push).toHaveBeenCalledWith("/en/otp?phone=%2B260971234567&flow=signin");
    });
  });
});

describe("AuthLoginShell — email is the default tab while phone OTP is off (COD pilot)", () => {
  it.each(["customer", "vendor"] as const)(
    "%s: email form first, no phone toggle while phone sign-in is off",
    (variant) => {
      render(
        <AuthLoginShell
          locale="en"
          variant={variant}
          labels={labels}
          defaultNextPath="/en"
          showSignupLink={false}
        />,
      );

      expect(screen.getByLabelText(/email address/i)).toBeInTheDocument();
      expect(
        screen.queryByRole("textbox", { name: /phone|mobile|whatsapp/i }),
      ).not.toBeInTheDocument();
      expect(screen.queryByText("Continue with WhatsApp")).not.toBeInTheDocument();
    },
  );
});

describe("AuthLoginShell and AuthSignupShell — deep links cannot open phone while OTP is off", () => {
  afterEach(() => {
    window.localStorage.clear();
    window.history.replaceState({}, "", "/en/login");
  });

  it("login: ?method=phone and a stored phone preference keep the email form", () => {
    window.history.replaceState({}, "", "/en/login?method=phone");
    window.localStorage.setItem("vergeo5_auth_signin_method", "phone");

    render(
      <AuthLoginShell
        locale="en"
        variant="customer"
        labels={labels}
        defaultNextPath="/en"
        phoneOtpEnabled={false}
      />,
    );

    expect(screen.getByLabelText(/email address/i)).toBeInTheDocument();
    expect(
      screen.queryByRole("textbox", { name: /phone|mobile|whatsapp/i }),
    ).not.toBeInTheDocument();
    expect(screen.queryByTestId("phone-signin-toggle")).not.toBeInTheDocument();
  });

  it("signup: ?method=phone and a stored phone preference keep the email form", () => {
    window.history.replaceState({}, "", "/en/signup?method=phone");
    window.localStorage.setItem("vergeo5_auth_signin_method", "phone");

    render(
      <AuthSignupShell
        locale="en"
        labels={{
          ...labels,
          loginPrompt: "Have an account?",
          loginLink: "Sign in",
        }}
        defaultNextPath="/en"
        phoneOtpEnabled={false}
      />,
    );

    expect(screen.getByLabelText(/email address/i)).toBeInTheDocument();
    expect(
      screen.queryByRole("textbox", { name: /phone|mobile|whatsapp/i }),
    ).not.toBeInTheDocument();
    expect(screen.queryByTestId("phone-signin-toggle")).not.toBeInTheDocument();
  });

  it("signup: shows the password rule under the box and links the terms and privacy lines", () => {
    window.history.replaceState({}, "", "/en/signup");

    render(
      <AuthSignupShell
        locale="en"
        labels={{
          ...labels,
          email: { ...labels.email, passwordHelp: "Use 8 or more letters or numbers." },
          loginPrompt: "Have an account?",
          loginLink: "Sign in",
          termsNotice: "By creating an account you agree to the {terms} and the {privacy}.",
          termsLabel: "Terms of service",
          privacyLabel: "Privacy policy",
        }}
        defaultNextPath="/en"
        phoneOtpEnabled={false}
      />,
    );

    expect(screen.getByText("Use 8 or more letters or numbers.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Terms of service" })).toHaveAttribute(
      "href",
      "/en/legal/terms",
    );
    expect(screen.getByRole("link", { name: "Privacy policy" })).toHaveAttribute(
      "href",
      "/en/legal/privacy",
    );
    expect(screen.getByTestId("signup-terms-notice")).toHaveTextContent(
      "By creating an account you agree to the Terms of service and the Privacy policy.",
    );
  });

  it("login: does not show the password rule or the terms line", () => {
    render(
      <AuthLoginShell
        locale="en"
        variant="customer"
        labels={{
          ...labels,
          email: { ...labels.email, passwordHelp: "Use 8 or more letters or numbers." },
        }}
        defaultNextPath="/en"
        phoneOtpEnabled={false}
      />,
    );
    expect(screen.queryByText("Use 8 or more letters or numbers.")).not.toBeInTheDocument();
    expect(screen.queryByTestId("signup-terms-notice")).not.toBeInTheDocument();
  });

  it("login: with OTP on, ?method=email opens the email form", async () => {
    window.history.replaceState({}, "", "/en/login?method=email");

    render(
      <AuthLoginShell
        locale="en"
        variant="customer"
        labels={labels}
        defaultNextPath="/en"
        phoneOtpEnabled
      />,
    );

    expect(await screen.findByLabelText(/email address/i)).toBeInTheDocument();
  });
});

describe("the divider only appears when something sits below it", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("is hidden on login and signup when phone sign-in and Google are both off", async () => {
    vi.stubEnv("NEXT_PUBLIC_GOOGLE_AUTH_ENABLED", "false");
    const login = render(
      <AuthLoginShell
        locale="en"
        variant="customer"
        labels={labels}
        defaultNextPath="/en"
        phoneOtpEnabled={false}
      />,
    );
    expect(await screen.findByLabelText(/email address/i)).toBeInTheDocument();
    expect(screen.queryByText("or")).not.toBeInTheDocument();
    login.unmount();

    render(
      <AuthSignupShell
        locale="en"
        labels={{ ...labels, title: "t", subtitle: "s", loginPrompt: "p", loginLink: "l" }}
        defaultNextPath="/en"
        phoneOtpEnabled={false}
      />,
    );
    expect(await screen.findByLabelText(/email address/i)).toBeInTheDocument();
    expect(screen.queryByText("or")).not.toBeInTheDocument();
  });

  it("is shown when Google sign-in is on", async () => {
    vi.stubEnv("NEXT_PUBLIC_GOOGLE_AUTH_ENABLED", "true");
    render(
      <AuthLoginShell
        locale="en"
        variant="customer"
        labels={labels}
        defaultNextPath="/en"
        phoneOtpEnabled={false}
      />,
    );
    expect(await screen.findByText("or")).toBeInTheDocument();
  });
});
