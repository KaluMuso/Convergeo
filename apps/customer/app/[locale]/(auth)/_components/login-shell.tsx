"use client";

import { getBrowserClient } from "@vergeo/auth/browser-client-lazy";
import { isGoogleAuthEnabled } from "@vergeo/auth/google-auth";
import { isPhoneOtpEnabled } from "@vergeo/auth/phone-otp";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import {
  persistAuthMethod,
  resolveAuthSigninMethod,
  type AuthSigninMethod,
} from "./auth-method-preference";
import { resolvePostAuthPath } from "./auth-utils";
import { EmailForm } from "./email-form";
import { GoogleButton } from "./google-button";
import { PhoneForm } from "./phone-form";
import { navigateAfterPortalAuth } from "./post-auth-navigation";

import type { AuthPortal } from "@vergeo/auth/portal";

export type AuthAppVariant = AuthPortal;

export type AuthLoginLabels = {
  title: string;
  subtitle: string;
  phone: {
    countryCode: string;
    nationalNumber: string;
    phoneLabel: string;
    phoneHelp: string;
    phonePlaceholder: string;
    submit: string;
    loading: string;
    required: string;
    invalidPhone: string;
    sendFailed: string;
    throttled: string;
  };
  email: {
    emailLabel: string;
    passwordLabel: string;
    submit: string;
    loading: string;
    required: string;
    invalidEmail: string;
    invalidPassword: string;
    generic: string;
    throttled: string;
    invalidCredentials: string;
    emailNotConfirmed: string;
    alreadyRegistered: string;
    network?: string;
    unavailable?: string;
    forgotPassword?: string;
  };
  divider: string;
  emailToggle: string;
  phoneToggle: string;
  phoneComingSoon?: string;
  google: string;
  googleLoading: string;
  signupPrompt?: string;
  signupLink?: string;
  genericError: string;
};

type AuthLoginShellProps = {
  locale: string;
  variant: AuthAppVariant;
  labels: AuthLoginLabels;
  otpPath?: string;
  signupPath?: string;
  defaultNextPath: string;
  nextParam?: string | null;
  showSignupLink?: boolean;
  phoneEnabled?: boolean;
  /** Build-time phone OTP flag from the server page — keeps SSR and hydration aligned. */
  phoneOtpEnabled?: boolean;
};

function useOAuthCodeCompletion({
  locale,
  portal,
  nextParam,
  defaultNextPath,
  genericError,
  setOauthError,
}: {
  locale: string;
  portal: AuthAppVariant;
  nextParam?: string | null;
  defaultNextPath: string;
  genericError: string;
  setOauthError: (error: string) => void;
}) {
  const router = useRouter();
  const activeCodeRef = useRef<string | null>(null);
  const exchangeRef = useRef<{ code: string; result: Promise<boolean> } | null>(null);
  const completedCodeRef = useRef<string | null>(null);

  useEffect(() => {
    let active = true;
    const code = new URLSearchParams(window.location.search).get("code");
    activeCodeRef.current = code;

    if (code && completedCodeRef.current !== code) {
      if (exchangeRef.current?.code !== code) {
        const result = (async () => {
          const supabase = await getBrowserClient();
          // Do not spend a single-use code after the callback page has left.
          if (activeCodeRef.current !== code) return false;
          const { error } = await supabase.auth.exchangeCodeForSession(code);
          if (error) throw error;
          return true;
        })();
        exchangeRef.current = { code, result };
      }

      void exchangeRef.current.result
        .then(async (exchanged) => {
          if (!active || !exchanged || completedCodeRef.current === code) return;
          completedCodeRef.current = code;
          try {
            await navigateAfterPortalAuth({
              router,
              locale,
              portal,
              nextParam,
              fallbackPath: defaultNextPath,
            });
          } catch {
            if (active) setOauthError(genericError);
          }
        })
        .catch(() => {
          if (active && completedCodeRef.current !== code) {
            completedCodeRef.current = code;
            setOauthError(genericError);
          }
        });
    }

    return () => {
      active = false;
      activeCodeRef.current = null;
    };
  }, [defaultNextPath, genericError, locale, nextParam, portal, router, setOauthError]);
}

function PhoneMethodPrompt({
  otpEnabled,
  method,
  phoneToggle,
  phoneComingSoon,
  onSwitchToPhone,
}: {
  otpEnabled: boolean;
  method: AuthSigninMethod;
  phoneToggle: string;
  phoneComingSoon?: string;
  onSwitchToPhone: () => void;
}) {
  if (method !== "email") {
    return null;
  }

  if (otpEnabled) {
    return (
      <button
        type="button"
        className="min-h-11 font-body text-sm text-primary underline-offset-2 hover:underline"
        onClick={onSwitchToPhone}
      >
        {phoneToggle}
      </button>
    );
  }

  if (!phoneComingSoon) {
    return null;
  }

  return (
    <p aria-disabled="true" className="text-center font-body text-sm text-text-3">
      {phoneComingSoon}
    </p>
  );
}

function useAuthSigninMethodState(options: {
  otpEnabled: boolean;
  phoneEnabled?: boolean;
  defaultWhenOtpOn?: AuthSigninMethod;
}) {
  const { otpEnabled, phoneEnabled = true, defaultWhenOtpOn = "phone" } = options;
  const [method, setMethod] = useState<AuthSigninMethod>(() =>
    resolveAuthSigninMethod({ otpEnabled, phoneEnabled, defaultWhenOtpOn }),
  );

  useEffect(() => {
    const resolved = resolveAuthSigninMethod({ otpEnabled, phoneEnabled, defaultWhenOtpOn });
    setMethod(resolved);
  }, [defaultWhenOtpOn, otpEnabled, phoneEnabled]);

  const switchToEmail = () => {
    setMethod("email");
    persistAuthMethod("email");
  };
  const switchToPhone = () => {
    if (!otpEnabled || !phoneEnabled) {
      return;
    }
    setMethod("phone");
    persistAuthMethod("phone");
  };

  return { method, switchToEmail, switchToPhone };
}

export function AuthLoginShell({
  locale,
  variant,
  labels,
  otpPath = "/otp",
  signupPath = "/signup",
  defaultNextPath,
  nextParam,
  showSignupLink = variant === "customer",
  phoneEnabled = true,
  phoneOtpEnabled,
}: AuthLoginShellProps) {
  const otpEnabled = phoneOtpEnabled ?? isPhoneOtpEnabled();
  const { method, switchToEmail, switchToPhone } = useAuthSigninMethodState({
    otpEnabled,
    phoneEnabled,
  });
  const [oauthError, setOauthError] = useState<string | null>(null);

  const switchToEmailClearingOauth = () => {
    switchToEmail();
    setOauthError(null);
  };
  const switchToPhoneClearingOauth = () => {
    switchToPhone();
    setOauthError(null);
  };

  const postAuthPath = resolvePostAuthPath(locale, nextParam, defaultNextPath);

  useOAuthCodeCompletion({
    locale,
    portal: variant,
    nextParam,
    defaultNextPath,
    genericError: labels.genericError,
    setOauthError,
  });

  return (
    <div className="flex w-full flex-col gap-6">
      <header className="space-y-1.5 text-center">
        <h1 className="font-display text-h2 text-display-ink">{labels.title}</h1>
        <p className="font-body text-sm text-text-2">{labels.subtitle}</p>
      </header>

      {phoneEnabled && otpEnabled && method === "phone" ? (
        // `nextParam` must reach PhoneForm too: middleware bounces a protected
        // route to `/{locale}/login?next=…`, and without this the phone leg
        // built its OTP URL from `{ phone }` alone and silently dropped the
        // destination that email/OAuth both keep.
        <PhoneForm
          key="phone"
          locale={locale}
          labels={labels.phone}
          otpPath={otpPath}
          mode="login"
          nextParam={nextParam}
          emailFallbackLabel={labels.emailToggle}
          onEmailFallback={switchToEmailClearingOauth}
        />
      ) : (
        <EmailForm
          key="email"
          locale={locale}
          labels={labels.email}
          mode="login"
          portal={variant}
          defaultNextPath={defaultNextPath}
          nextParam={nextParam}
        />
      )}

      <div className="flex items-center gap-3">
        <span className="h-px flex-1 bg-border" aria-hidden="true" />
        <span className="font-body text-xs uppercase tracking-wide text-text-3">
          {labels.divider}
        </span>
        <span className="h-px flex-1 bg-border" aria-hidden="true" />
      </div>

      {phoneEnabled ? (
        <PhoneMethodPrompt
          otpEnabled={otpEnabled}
          method={method}
          phoneToggle={labels.phoneToggle}
          phoneComingSoon={labels.phoneComingSoon}
          onSwitchToPhone={switchToPhoneClearingOauth}
        />
      ) : null}

      {isGoogleAuthEnabled() ? (
        <GoogleButton
          label={labels.google}
          loadingLabel={labels.googleLoading}
          locale={locale}
          nextPath={postAuthPath}
          onError={() => setOauthError(labels.genericError)}
        />
      ) : null}

      {oauthError ? (
        <p role="alert" className="text-center font-body text-sm text-danger">
          {oauthError}
        </p>
      ) : null}

      {showSignupLink && labels.signupPrompt && labels.signupLink ? (
        <p className="text-center font-body text-sm text-text-2">
          {labels.signupPrompt}{" "}
          <Link
            href={`/${locale}${signupPath}${nextParam ? `?next=${encodeURIComponent(nextParam)}` : ""}`}
            className="font-medium text-primary underline-offset-2 hover:underline"
          >
            {labels.signupLink}
          </Link>
        </p>
      ) : null}
    </div>
  );
}

export type AuthSignupLabels = {
  title: string;
  subtitle: string;
  phone: AuthLoginLabels["phone"];
  email: AuthLoginLabels["email"] & { submit: string };
  divider: string;
  emailToggle: string;
  phoneToggle: string;
  phoneComingSoon?: string;
  google: string;
  googleLoading: string;
  loginPrompt: string;
  loginLink: string;
  genericError: string;
};

type AuthSignupShellProps = {
  locale: string;
  labels: AuthSignupLabels;
  otpPath?: string;
  loginPath?: string;
  defaultNextPath: string;
  nextParam?: string | null;
  /** Which portal the new account is created for (vendor = seller sign-up). */
  portal?: AuthPortal;
  phoneOtpEnabled?: boolean;
};

export function AuthSignupShell({
  locale,
  labels,
  otpPath = "/otp",
  loginPath = "/login",
  defaultNextPath,
  nextParam,
  portal = "customer",
  phoneOtpEnabled,
}: AuthSignupShellProps) {
  const otpEnabled = phoneOtpEnabled ?? isPhoneOtpEnabled();
  const { method, switchToEmail, switchToPhone } = useAuthSigninMethodState({ otpEnabled });
  const [oauthError, setOauthError] = useState<string | null>(null);

  const switchToEmailClearingOauth = () => {
    switchToEmail();
    setOauthError(null);
  };
  const switchToPhoneClearingOauth = () => {
    switchToPhone();
    setOauthError(null);
  };

  const postAuthPath = resolvePostAuthPath(locale, nextParam, defaultNextPath);

  useOAuthCodeCompletion({
    locale,
    portal,
    nextParam,
    defaultNextPath,
    genericError: labels.genericError,
    setOauthError,
  });

  return (
    <div className="flex w-full flex-col gap-6">
      <header className="space-y-1.5 text-center">
        <h1 className="font-display text-h2 text-display-ink">{labels.title}</h1>
        <p className="font-body text-sm text-text-2">{labels.subtitle}</p>
      </header>

      {otpEnabled && method === "phone" ? (
        <PhoneForm
          key="phone"
          locale={locale}
          labels={labels.phone}
          otpPath={otpPath}
          mode="signup"
          nextParam={nextParam}
          emailFallbackLabel={labels.emailToggle}
          onEmailFallback={switchToEmailClearingOauth}
        />
      ) : (
        <EmailForm
          key="email"
          locale={locale}
          labels={labels.email}
          mode="signup"
          portal={portal}
          defaultNextPath={defaultNextPath}
          nextParam={nextParam}
        />
      )}

      <div className="flex items-center gap-3">
        <span className="h-px flex-1 bg-border" aria-hidden="true" />
        <span className="font-body text-xs uppercase tracking-wide text-text-3">
          {labels.divider}
        </span>
        <span className="h-px flex-1 bg-border" aria-hidden="true" />
      </div>

      <PhoneMethodPrompt
        otpEnabled={otpEnabled}
        method={method}
        phoneToggle={labels.phoneToggle}
        phoneComingSoon={labels.phoneComingSoon}
        onSwitchToPhone={switchToPhoneClearingOauth}
      />

      {isGoogleAuthEnabled() ? (
        <GoogleButton
          label={labels.google}
          loadingLabel={labels.googleLoading}
          locale={locale}
          nextPath={postAuthPath}
          onError={() => setOauthError(labels.genericError)}
        />
      ) : null}

      {oauthError ? (
        <p role="alert" className="text-center font-body text-sm text-danger">
          {oauthError}
        </p>
      ) : null}

      <p className="text-center font-body text-sm text-text-2">
        {labels.loginPrompt}{" "}
        <Link
          href={`/${locale}${loginPath}${nextParam ? `?next=${encodeURIComponent(nextParam)}` : ""}`}
          className="font-medium text-primary underline-offset-2 hover:underline"
        >
          {labels.loginLink}
        </Link>
      </p>
    </div>
  );
}
