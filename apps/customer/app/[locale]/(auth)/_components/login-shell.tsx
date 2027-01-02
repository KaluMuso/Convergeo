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
    codeLimit?: string;
    throttled: string;
  };
  email: {
    emailLabel: string;
    passwordLabel: string;
    passwordHelp?: string;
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

/**
 * Sign-in method state. The first render matches the server (phone only when OTP is
 * live); `?method=` and the stored preference are applied after mount and are ignored
 * while phone OTP is off, so a stale link or saved choice never opens the phone form.
 */
function useAuthSigninMethodState(options: { otpEnabled: boolean; phoneEnabled?: boolean }) {
  const { otpEnabled, phoneEnabled = true } = options;
  const phoneLive = otpEnabled && phoneEnabled;
  const [method, setMethod] = useState<AuthSigninMethod>(phoneLive ? "phone" : "email");

  useEffect(() => {
    setMethod(resolveAuthSigninMethod({ otpEnabled, phoneEnabled }));
  }, [otpEnabled, phoneEnabled]);

  const switchToEmail = () => {
    setMethod("email");
    persistAuthMethod("email");
  };
  const switchToPhone = () => {
    if (!phoneLive) return;
    setMethod("phone");
    persistAuthMethod("phone");
  };

  return { method: phoneLive ? method : "email", switchToEmail, switchToPhone };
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
  const signin = useAuthSigninMethodState({ otpEnabled, phoneEnabled });
  const { method } = signin;
  // The divider only makes sense when something sits below it.
  const showAlternatives =
    (phoneEnabled && otpEnabled && method === "email") || isGoogleAuthEnabled();
  const [oauthError, setOauthError] = useState<string | null>(null);
  const switchToEmail = () => {
    signin.switchToEmail();
    setOauthError(null);
  };
  const switchToPhone = () => {
    signin.switchToPhone();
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
          onEmailFallback={switchToEmail}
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

      {showAlternatives ? (
        <div className="flex items-center gap-3">
          <span className="h-px flex-1 bg-border" aria-hidden="true" />
          <span className="font-body text-xs uppercase tracking-wide text-text-3">
            {labels.divider}
          </span>
          <span className="h-px flex-1 bg-border" aria-hidden="true" />
        </div>
      ) : null}

      {phoneEnabled && otpEnabled && method === "email" ? (
        <button
          type="button"
          className="min-h-11 font-body text-sm text-primary underline-offset-2 hover:underline disabled:cursor-not-allowed disabled:text-text-3 disabled:no-underline"
          onClick={switchToPhone}
          disabled={!otpEnabled}
          data-testid="phone-signin-toggle"
        >
          {labels.phoneToggle}
        </button>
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
            className="inline-flex min-h-11 items-center font-medium text-primary underline-offset-2 hover:underline"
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
  google: string;
  googleLoading: string;
  loginPrompt: string;
  loginLink: string;
  /** "By creating an account you agree to the {terms} and the {privacy}." */
  termsNotice?: string;
  termsLabel?: string;
  privacyLabel?: string;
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
  const signin = useAuthSigninMethodState({ otpEnabled });
  const { method } = signin;
  const showAlternatives = (otpEnabled && method === "email") || isGoogleAuthEnabled();
  const [oauthError, setOauthError] = useState<string | null>(null);
  const switchToEmail = () => {
    signin.switchToEmail();
    setOauthError(null);
  };
  const switchToPhone = () => {
    signin.switchToPhone();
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
          onEmailFallback={switchToEmail}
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

      {showAlternatives ? (
        <div className="flex items-center gap-3">
          <span className="h-px flex-1 bg-border" aria-hidden="true" />
          <span className="font-body text-xs uppercase tracking-wide text-text-3">
            {labels.divider}
          </span>
          <span className="h-px flex-1 bg-border" aria-hidden="true" />
        </div>
      ) : null}

      {otpEnabled && method === "email" ? (
        <button
          type="button"
          className="min-h-11 font-body text-sm text-primary underline-offset-2 hover:underline disabled:cursor-not-allowed disabled:text-text-3 disabled:no-underline"
          onClick={switchToPhone}
          disabled={!otpEnabled}
          data-testid="phone-signin-toggle"
        >
          {labels.phoneToggle}
        </button>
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

      {labels.termsNotice && labels.termsLabel && labels.privacyLabel ? (
        <p className="text-center font-body text-xs text-text-2" data-testid="signup-terms-notice">
          {labels.termsNotice.split(/(\{terms\}|\{privacy\})/).map((part, index) => {
            if (part === "{terms}") {
              return (
                <Link
                  key={index}
                  href={`/${locale}/legal/terms`}
                  className="font-medium text-primary underline underline-offset-2"
                >
                  {labels.termsLabel}
                </Link>
              );
            }
            if (part === "{privacy}") {
              return (
                <Link
                  key={index}
                  href={`/${locale}/legal/privacy`}
                  className="font-medium text-primary underline underline-offset-2"
                >
                  {labels.privacyLabel}
                </Link>
              );
            }
            return <span key={index}>{part}</span>;
          })}
        </p>
      ) : null}

      <p className="text-center font-body text-sm text-text-2">
        {labels.loginPrompt}{" "}
        <Link
          href={`/${locale}${loginPath}${nextParam ? `?next=${encodeURIComponent(nextParam)}` : ""}`}
          className="inline-flex min-h-11 min-w-11 items-center justify-center font-medium text-primary underline-offset-2 hover:underline"
        >
          {labels.loginLink}
        </Link>
      </p>
    </div>
  );
}
