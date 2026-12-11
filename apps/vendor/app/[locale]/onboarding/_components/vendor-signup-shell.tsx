"use client";

import { getBrowserClient } from "@vergeo/auth/browser-client-lazy";
import { isGoogleAuthEnabled } from "@vergeo/auth/google-auth";
import { isPhoneOtpEnabled } from "@vergeo/auth/phone-otp";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { resolvePostAuthPath } from "../../../../../customer/app/[locale]/(auth)/_components/auth-utils";
import { GoogleButton } from "../../../../../customer/app/[locale]/(auth)/_components/google-button";
import { PhoneForm } from "../../../../../customer/app/[locale]/(auth)/_components/phone-form";
import { navigateAfterPortalAuth } from "../../../../../customer/app/[locale]/(auth)/_components/post-auth-navigation";

import {
  VendorSignupEmailForm,
  type VendorSignupEmailFormLabels,
} from "./vendor-signup-email-form";

import type { AuthLoginLabels } from "../../../../../customer/app/[locale]/(auth)/_components/login-shell";

export type VendorSignupShellLabels = {
  title: string;
  subtitle: string;
  phone: AuthLoginLabels["phone"];
  email: VendorSignupEmailFormLabels;
  divider: string;
  emailToggle: string;
  phoneToggle: string;
  google: string;
  googleLoading: string;
  loginPrompt: string;
  loginLink: string;
  genericError: string;
};

type VendorSignupShellProps = {
  locale: string;
  labels: VendorSignupShellLabels;
  otpPath?: string;
  loginPath?: string;
  defaultNextPath: string;
  nextParam?: string | null;
  phoneOtpEnabled?: boolean;
};

function useVendorOAuthCodeCompletion({
  locale,
  nextParam,
  defaultNextPath,
  genericError,
  setOauthError,
}: {
  locale: string;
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
              portal: "vendor",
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
  }, [defaultNextPath, genericError, locale, nextParam, router, setOauthError]);
}

/**
 * Seller sign-up chrome with a vendor onboarding email confirmation dead end
 * (resend + wrong email). Phone and Google reuse shared auth field components only.
 */
export function VendorSignupShell({
  locale,
  labels,
  otpPath = "/otp",
  loginPath = "/login",
  defaultNextPath,
  nextParam,
  phoneOtpEnabled,
}: VendorSignupShellProps) {
  const otpEnabled = phoneOtpEnabled ?? isPhoneOtpEnabled();
  const [method, setMethod] = useState<"phone" | "email">(otpEnabled ? "phone" : "email");
  const [oauthError, setOauthError] = useState<string | null>(null);

  const switchToEmail = () => {
    setMethod("email");
    setOauthError(null);
  };
  const switchToPhone = () => {
    setMethod("phone");
    setOauthError(null);
  };

  const postAuthPath = resolvePostAuthPath(locale, nextParam, defaultNextPath);

  useVendorOAuthCodeCompletion({
    locale,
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

      {method === "phone" ? (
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
        <VendorSignupEmailForm
          key="email"
          locale={locale}
          labels={labels.email}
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

      {method === "email" ? (
        <button
          type="button"
          className="min-h-11 font-body text-sm text-primary underline-offset-2 hover:underline"
          onClick={switchToPhone}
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
