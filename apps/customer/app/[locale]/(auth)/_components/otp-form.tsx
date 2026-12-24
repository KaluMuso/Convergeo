"use client";

import { getBrowserClient } from "@vergeo/auth/browser-client-lazy";
import { Button } from "@vergeo/ui/src/button";
import { OtpField } from "@vergeo/ui/src/otp-field";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { CodeNotArriving } from "../../_components/code-not-arriving";

import {
  isCodeLimitError,
  isLostConnection,
  parseAuthError,
  parseRetryAfterFromResponse,
  RESEND_COOLDOWN_SECONDS,
} from "./auth-utils";
import { navigateAfterPortalAuth } from "./post-auth-navigation";
import { ResendCountdown } from "./resend-countdown";

import type { AuthPortal } from "@vergeo/auth/portal";

type OtpFormLabels = {
  ariaGroup: string;
  digitLabel: string;
  submit: string;
  loading: string;
  resend: string;
  resendIn: string;
  changePhone: string;
  wrongCode: string;
  expired: string;
  throttled: string;
  generic: string;
  sendFailed: string;
  codeLimit?: string;
  sayHiHint?: string;
  sayHiLink?: string;
  otherSignIn?: string;
};

type OtpFormProps = {
  locale: string;
  phone: string;
  labels: OtpFormLabels;
  loginPath: string;
  portal?: AuthPortal;
  defaultNextPath: string;
  nextParam?: string | null;
  /** Sign-in codes never create accounts, so a refused resend must look like an accepted one. */
  signIn?: boolean;
};

export function OtpForm({
  locale,
  phone,
  labels,
  loginPath,
  portal = "customer",
  defaultNextPath,
  nextParam,
  signIn = false,
}: OtpFormProps) {
  const router = useRouter();
  const [code, setCode] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  /**
   * Single-flight lock for OTP verification.
   *
   * A `loading` STATE flag cannot do this job. Verification has two independent
   * triggers — OtpField auto-submits via `onComplete` the instant the sixth
   * digit lands, and the Verify button's `onClick` — and `setLoading(true)`
   * only takes effect on the next render commit. A second trigger firing before
   * that commit (a click arriving in the same tick as the auto-submit, which is
   * exactly what a fast client does) still reads `loading === false` from its
   * own render closure and fires a duplicate `verifyOtp` for one submission.
   * Run #68's Vendor OTP traces show two POSTs to /auth/v1/verify for a single
   * code; the second necessarily races the first for an already-spent OTP.
   *
   * A ref mutation is synchronous and immediately visible to every subsequent
   * call in the same tick, so acquiring it before the first `await` closes the
   * window. This is the same guarantee OtpField already gives its own
   * `onComplete` via `completedRef` — the form just never applied it here.
   */
  const verifyingRef = useRef(false);
  // Supabase OTPs are single-use. Once accepted, a later cart reconciliation
  // failure may be retried, but the spent code must never be submitted again.
  const authAcceptedRef = useRef(false);

  const handleVerify = async (otpCode: string) => {
    // Acquire synchronously, before any await, or the guard is not a guard.
    if (otpCode.length !== 6 || verifyingRef.current) {
      return;
    }
    verifyingRef.current = true;

    setErrorMessage(null);
    setLoading(true);

    try {
      if (!authAcceptedRef.current) {
        const supabase = await getBrowserClient();
        const { error } = await supabase.auth.verifyOtp({
          phone,
          token: otpCode,
          type: "sms",
        });

        if (error) {
          const parsed = parseAuthError(error);
          if (parsed.code === "throttled" && parsed.retryAfterSeconds) {
            setErrorMessage(
              labels.throttled.replace("{seconds}", String(parsed.retryAfterSeconds)),
            );
          } else if (parsed.code === "wrong_code") {
            setErrorMessage(labels.wrongCode);
          } else if (parsed.code === "expired") {
            setErrorMessage(labels.expired);
          } else {
            setErrorMessage(labels.generic);
          }
          // Recoverable: the user must be able to correct and resubmit the code.
          verifyingRef.current = false;
          setLoading(false);
          return;
        }

        authAcceptedRef.current = true;
      }

      // Deliberately NOT released after navigation succeeds: the code is
      // consumed and the component is transitioning away.
      await navigateAfterPortalAuth({
        router,
        locale,
        portal,
        nextParam,
        fallbackPath: defaultNextPath,
      });
    } catch (response) {
      // Re-arm only this flight. If OTP acceptance already succeeded, the next
      // submit skips verifyOtp and retries post-auth reconciliation/navigation.
      verifyingRef.current = false;
      setLoading(false);

      if (response instanceof Response && response.status === 429) {
        let body: unknown;
        try {
          body = await response.json();
        } catch {
          body = undefined;
        }
        const retryAfter = parseRetryAfterFromResponse(response, body) ?? 60;
        setErrorMessage(labels.throttled.replace("{seconds}", String(retryAfter)));
        return;
      }
      setErrorMessage(labels.generic);
    }
  };

  const handleResend = async () => {
    setErrorMessage(null);
    let supabase: Awaited<ReturnType<typeof getBrowserClient>>;
    try {
      supabase = await getBrowserClient();
    } catch (loadError) {
      setErrorMessage(labels.sendFailed);
      throw loadError;
    }
    const { error } = await supabase.auth.signInWithOtp({
      phone,
      // A resend never creates an account: the first send already did for sign-up, and a
      // sign-in code (customer or vendor) must not open a new account by a side door.
      options: { shouldCreateUser: false },
    });

    if (signIn && error && !isCodeLimitError(error) && !isLostConnection(error)) {
      // A refused sign-in resend (no account) must look like an accepted one, so it returns without
      // an error. Sign-up keeps its real error: that account exists, nothing to hide.
      return;
    }

    if (error) {
      // A resend 429 is the code limit (3 per 10 minutes) with no retry-after; do not invent a wait.
      setErrorMessage(
        isCodeLimitError(error) ? (labels.codeLimit ?? labels.sendFailed) : labels.sendFailed,
      );
      throw error;
    }
  };

  return (
    <div className="flex w-full flex-col gap-6">
      <div className="flex flex-col gap-3">
        <OtpField
          value={code}
          onChange={setCode}
          onComplete={(value) => {
            void handleVerify(value);
          }}
          disabled={loading}
          ariaLabel={labels.ariaGroup}
          getDigitAriaLabel={(index) =>
            labels.digitLabel.replace("{position}", String(index + 1)).replace("{total}", "6")
          }
        />
        {errorMessage ? (
          <p role="alert" className="text-center font-body text-sm text-danger">
            {errorMessage}
          </p>
        ) : null}
      </div>

      <Button
        type="button"
        size="lg"
        className="w-full"
        loading={loading}
        loadingLabel={labels.loading}
        disabled={code.length !== 6}
        onClick={() => {
          void handleVerify(code);
        }}
      >
        {labels.submit}
      </Button>

      <ResendCountdown
        cooldownSeconds={RESEND_COOLDOWN_SECONDS}
        onResend={handleResend}
        resendLabel={labels.resend}
        resendInLabel={labels.resendIn}
        loadingLabel={labels.loading}
      />

      <CodeNotArriving
        hint={labels.sayHiHint}
        linkLabel={labels.sayHiLink}
        other={{
          href: `/${locale}${loginPath}${nextParam ? `?next=${encodeURIComponent(nextParam)}` : ""}`,
          label: labels.otherSignIn,
        }}
      />

      <Link
        href={`/${locale}${loginPath}`}
        className="text-center font-body text-sm text-primary underline-offset-2 hover:underline"
      >
        {labels.changePhone}
      </Link>
    </div>
  );
}
