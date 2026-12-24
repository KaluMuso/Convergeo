"use client";

import { getBrowserClient } from "@vergeo/auth/browser-client-lazy";
import { isPhoneOtpEnabled } from "@vergeo/auth/phone-otp";
import { ApiError, createApiClient } from "@vergeo/config";
import { Button } from "@vergeo/ui/src/button";
import { FormField } from "@vergeo/ui/src/form-field";
import { Input } from "@vergeo/ui/src/input";
import { OtpField } from "@vergeo/ui/src/otp-field";
import { WhatsappOptInField } from "@vergeo/ui/src/whatsapp-opt-in-field";
import { useEffect, useRef, useState, type FormEvent } from "react";

import {
  DEFAULT_COUNTRY_CODE,
  formatE164,
  isCodeLimitError,
  isValidZambianMobile,
  normalizeNationalNumber,
  parseAuthError,
  RESEND_COOLDOWN_SECONDS,
} from "../../../(auth)/_components/auth-utils";
import { ResendCountdown } from "../../../(auth)/_components/resend-countdown";
import { getApiBaseUrl } from "../../../../../lib/api-base-url";
import {
  reconcileCustomerSession,
  type CustomerSession,
  useSession,
} from "../../../../../lib/customer-session";
import {
  checkoutStepHeadingProps,
  focusCheckoutStep,
} from "../../../../../lib/focus-checkout-step";
import { CodeNotArriving } from "../../../_components/code-not-arriving";
import {
  createAccountApiClient,
  patchWhatsappOptInIfTicked,
} from "../../../account/_components/account-api";
import { contactFieldMessageFromApiError } from "../_lib/contact-step-errors";

import {
  GuestSignInLinks,
  GuestSignInPrompt,
  type GuestSignInPromptLabels,
} from "./guest-sign-in-prompt";

export type ContactStepLabels = {
  title: string;
  subtitle: string;
  phoneLabel: string;
  phoneHelp: string;
  phonePlaceholder: string;
  countryCode: string;
  nationalNumber: string;
  sendOtp: string;
  verifyOtp: string;
  otpAria: string;
  otpDigit: string;
  resend: string;
  resendIn: string;
  sayHiHint?: string;
  sayHiLink?: string;
  otherSignIn?: string;
  changePhone: string;
  loading: string;
  required: string;
  invalidPhone: string;
  sendFailed: string;
  codeLimit?: string;
  wrongCode: string;
  expired: string;
  throttled: string;
  generic: string;
  skippedLoggedIn: string;
  needPhone: string;
  savePhone: string;
  saveFailed: string;
  phoneTaken: string;
  phoneMismatch?: string;
  /** Pilot: no SMS code yet, so a contact number for calls only (flag on). */
  needContactPhone?: string;
  contactOnlyNote?: string;
  saveContactPhone?: string;
  whatsappOptIn: string;
  whatsappStopHint: string;
  /** Shown to a signed-out shopper instead of the phone-code form while WhatsApp sign-in is off. */
  guestGate?: GuestSignInPromptLabels;
  /** No way to add a phone is left (codes off, no pilot contact-number path): point to support. */
  codesOff?: string;
  /** After a refused send: the same code screen for every number, so accounts are never revealed. */
  codeIfAccount?: string;
};

type StepContactProps = {
  labels: ContactStepLabels;
  /** `unverifiedPhone` is set only when the buyer gave a contact number for calls. */
  onComplete: (unverifiedPhone?: string) => void;
  showIntro?: boolean;
  /** After a shell-level contact API failure: show the phone form instead of auto-skip. */
  forcePhoneEntry?: boolean;
  initialFieldError?: string | null;
  initialUnverifiedAllowed?: boolean;
};

/** Sign-in page that returns to checkout. Read on the client: the code screen never renders on the server. */
function otherSignInHref(): string {
  const locale = window.location.pathname.split("/")[1] || "en";
  return `/${locale}/login?next=${encodeURIComponent(`/${locale}/checkout`)}`;
}

export function ContactStepIntro({
  labels,
}: {
  labels: Pick<ContactStepLabels, "title" | "subtitle">;
}) {
  return (
    <div className="space-y-1">
      <h2 {...checkoutStepHeadingProps()}>{labels.title}</h2>
      <p className="font-body text-sm text-text-2">{labels.subtitle}</p>
    </div>
  );
}

export function ContactStepSkeleton({
  loadingLabel,
  showIntro = false,
  labels,
}: {
  loadingLabel: string;
  showIntro?: boolean;
  labels?: Pick<ContactStepLabels, "countryCode" | "nationalNumber" | "phonePlaceholder">;
}) {
  return (
    <div className="space-y-4" data-testid="checkout-loading-skeleton" aria-busy="true">
      <p className="sr-only" aria-live="polite">
        {loadingLabel}
      </p>
      {showIntro ? (
        <div className="space-y-1" aria-hidden="true">
          <span className="block h-6 w-[60%] animate-pulse rounded bg-bg-2" />
          <span className="block h-4 w-[80%] animate-pulse rounded bg-bg-2" />
        </div>
      ) : null}
      <div className="flex flex-col gap-4">
        <div className="space-y-2">
          <span className="block h-4 w-32 animate-pulse rounded bg-bg-2" aria-hidden />
          <div className="flex min-w-0 gap-2">
            <Input
              size="lg"
              className="w-24 shrink-0 text-center font-mono"
              value={labels?.countryCode ?? DEFAULT_COUNTRY_CODE}
              readOnly
              tabIndex={-1}
              aria-label={labels?.countryCode ?? "Country code"}
            />
            <Input
              size="lg"
              className="min-w-0 flex-1 font-mono"
              type="tel"
              inputMode="numeric"
              autoComplete="tel-national"
              placeholder={labels?.phonePlaceholder}
              aria-label={labels?.nationalNumber ?? "Phone number"}
              readOnly
              tabIndex={-1}
              value=""
            />
          </div>
          <span className="block h-3 w-[70%] animate-pulse rounded bg-bg-2" aria-hidden />
        </div>
        <span className="block h-12 w-full animate-pulse rounded bg-bg-2" aria-hidden />
      </div>
    </div>
  );
}

/** Only a lost connection (status 0) keeps its own message. A 5xx also carries the same error name, and it
 * can depend on whether the number has an account, so it stays neutral. */
function isOfflineError(error: unknown): boolean {
  return (error as { status?: number } | null)?.status === 0;
}

function guestLocale(): string {
  return typeof window === "undefined" ? "en" : window.location.pathname.split("/")[1] || "en";
}

export function StepContact({
  labels,
  onComplete,
  showIntro = true,
  forcePhoneEntry = false,
  initialFieldError = null,
  initialUnverifiedAllowed = false,
}: StepContactProps) {
  const { session, loading: sessionLoading } = useSession();
  const [phase, setPhase] = useState<"phone" | "otp">("phone");
  const [countryCode] = useState(DEFAULT_COUNTRY_CODE);
  const [nationalNumber, setNationalNumber] = useState("");
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [accountNotice, setAccountNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [needsPhone, setNeedsPhone] = useState(false);
  /** Server says an unverified contact number is accepted (pilot flag on). */
  const [unverifiedAllowed, setUnverifiedAllowed] = useState(false);
  const [whatsappOptIn, setWhatsappOptIn] = useState(false);
  const whatsappOptInRef = useRef(false);
  const skippedRef = useRef(false);
  const mountedRef = useRef(false);
  const phoneFieldRef = useRef<HTMLDivElement>(null);
  // After a contact error, move focus to the phone field so keyboard and screen-reader users land on it.
  useEffect(() => {
    if (errorMessage) {
      phoneFieldRef.current?.querySelector<HTMLInputElement>('input[type="tel"]')?.focus();
    }
  }, [errorMessage, phase, needsPhone]);
  useEffect(() => {
    if (forcePhoneEntry) {
      skippedRef.current = true;
      setNeedsPhone(true);
      setUnverifiedAllowed(initialUnverifiedAllowed);
      if (initialFieldError) {
        setErrorMessage(initialFieldError);
      }
    }
  }, [forcePhoneEntry, initialFieldError, initialUnverifiedAllowed]);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);
  /** Single-flight lock for OTP verification — see handleVerifyOtp. */
  const verifyingRef = useRef(false);
  /** Reuse an accepted session on post-auth retries; never resubmit a spent OTP. */
  const acceptedSessionRef = useRef<CustomerSession | null>(null);

  /** Server sends the code (quota + clear "number taken" error), never the browser. */
  const sendAccountPhoneOtp = async (accessToken: string, e164: string) => {
    const client = createApiClient({
      baseUrl: getApiBaseUrl(),
      getToken: () => accessToken,
    });
    await client.request("/checkout/steps/contact/phone-otp", {
      method: "POST",
      body: JSON.stringify({ phone: e164 }),
    });
  };

  const setWhatsappOptInChoice = (next: boolean) => {
    whatsappOptInRef.current = next;
    setWhatsappOptIn(next);
  };

  const recordWhatsappOptInIfTicked = async (accessToken: string) => {
    const account = createAccountApiClient(() => accessToken);
    await patchWhatsappOptInIfTicked(
      (body) => account.patchPreferences(body),
      whatsappOptInRef.current,
    );
  };

  const completeContactStep = async (accessToken: string, contactPhone?: string) => {
    const client = createApiClient({
      baseUrl: getApiBaseUrl(),
      getToken: () => accessToken,
    });
    await client.request("/checkout/steps/contact", {
      method: "POST",
      body: JSON.stringify(contactPhone ? { phone: contactPhone } : {}),
    });
    await recordWhatsappOptInIfTicked(accessToken);
    requestAnimationFrame(() => focusCheckoutStep(document.body));
    onComplete(contactPhone);
  };

  const checkoutWhatsappOptIn = (
    <WhatsappOptInField
      id="checkout-whatsapp-opt-in"
      label={labels.whatsappOptIn}
      stopHint={labels.whatsappStopHint}
      checked={whatsappOptIn}
      disabled={loading}
      onChange={setWhatsappOptInChoice}
    />
  );

  useEffect(() => {
    if (sessionLoading || !session?.access_token || skippedRef.current || forcePhoneEntry) {
      return;
    }
    skippedRef.current = true;
    void completeContactStep(session.access_token).catch((error: unknown) => {
      // A signed-in buyer with no phone on the profile (email/Google sign-up)
      // must add one here; any other failure gets a visible retry. Never leave
      // the step without a way forward.
      if (error instanceof ApiError && error.code === "checkout.phone_required") {
        setUnverifiedAllowed(error.details.unverified_allowed === true);
        setNeedsPhone(true);
      } else {
        const fieldMessage = contactFieldMessageFromApiError(error, labels);
        setErrorMessage(fieldMessage ?? labels.saveFailed);
        if (fieldMessage) {
          setNeedsPhone(true);
        }
      }
    });
  }, [session, sessionLoading, labels, onComplete, forcePhoneEntry]);

  if (sessionLoading) {
    if (!showIntro) {
      return (
        <ContactStepSkeleton
          loadingLabel={labels.loading}
          labels={{
            countryCode: labels.countryCode,
            nationalNumber: labels.nationalNumber,
            phonePlaceholder: labels.phonePlaceholder,
          }}
        />
      );
    }
    return (
      <p className="font-body text-sm text-text-3" aria-live="polite">
        {labels.loading}
      </p>
    );
  }

  if (session?.access_token) {
    const accessToken = session.access_token;
    // Email/Google accounts have no confirmed phone. Never save a typed number:
    // text a code with Supabase's phone-change flow and only continue once the
    // API sees the number confirmed on the account.
    const handleSaveAccountPhone = async (event: FormEvent<HTMLFormElement>) => {
      event.preventDefault();
      setErrorMessage(null);
      if (!nationalNumber.trim()) {
        setErrorMessage(labels.required);
        return;
      }
      if (!isValidZambianMobile(nationalNumber)) {
        setErrorMessage(labels.invalidPhone);
        return;
      }
      const e164 = formatE164(countryCode, nationalNumber);
      setLoading(true);
      if (unverifiedAllowed) {
        // Pilot (flag on): no SMS code. The number is for calls only and is
        // never shown as verified; the shell saves it once the session exists.
        try {
          const client = createApiClient({
            baseUrl: getApiBaseUrl(),
            getToken: () => accessToken,
          });
          await client.request("/checkout/steps/contact", {
            method: "POST",
            body: JSON.stringify({ phone: e164 }),
          });
          await recordWhatsappOptInIfTicked(accessToken);
          if (!mountedRef.current) return;
          onComplete(e164);
        } catch (error: unknown) {
          if (!mountedRef.current) return;
          setErrorMessage(contactFieldMessageFromApiError(error, labels) ?? labels.saveFailed);
        } finally {
          if (mountedRef.current) setLoading(false);
        }
        return;
      }
      try {
        await sendAccountPhoneOtp(accessToken, e164);
        if (!mountedRef.current) return;
        setPhone(e164);
        setPhase("otp");
      } catch (error: unknown) {
        if (!mountedRef.current) return;
        const fieldMessage = contactFieldMessageFromApiError(error, labels);
        if (fieldMessage) {
          setErrorMessage(fieldMessage);
        } else if (error instanceof ApiError && error.code === "rate_limited") {
          const wait = Number(error.details.retry_after);
          setErrorMessage(
            Number.isFinite(wait) && wait > 0
              ? labels.throttled.replace("{seconds}", String(Math.ceil(wait)))
              : labels.sendFailed,
          );
        } else {
          setErrorMessage(labels.sendFailed);
        }
      } finally {
        if (mountedRef.current) setLoading(false);
      }
    };
    const handleVerifyAccountOtp = async (otpCode: string) => {
      if (otpCode.length !== 6 || verifyingRef.current) return;
      verifyingRef.current = true;
      setErrorMessage(null);
      setLoading(true);
      try {
        const supabase = await getBrowserClient();
        const { error } = await supabase.auth.verifyOtp({
          phone,
          token: otpCode,
          type: "phone_change",
        });
        if (error) {
          const parsed = parseAuthError(error);
          if (parsed.code === "wrong_code") setErrorMessage(labels.wrongCode);
          else if (parsed.code === "expired") setErrorMessage(labels.expired);
          else if (parsed.code === "throttled" && parsed.retryAfterSeconds) {
            setErrorMessage(
              labels.throttled.replace("{seconds}", String(parsed.retryAfterSeconds)),
            );
          } else setErrorMessage(labels.generic);
          return;
        }
        // The server reads the confirmed phone from the account; send no number.
        await completeContactStep(accessToken);
      } catch {
        if (mountedRef.current) setErrorMessage(labels.generic);
      } finally {
        verifyingRef.current = false;
        if (mountedRef.current) setLoading(false);
      }
    };
    const accountSendErrorMessage = (error: unknown): string => {
      const fieldMessage = contactFieldMessageFromApiError(error, labels);
      if (fieldMessage) return fieldMessage;
      if (error instanceof ApiError && error.code === "rate_limited") {
        const wait = Number(error.details.retry_after);
        return Number.isFinite(wait) && wait > 0
          ? labels.throttled.replace("{seconds}", String(Math.ceil(wait)))
          : (labels.codeLimit ?? labels.sendFailed);
      }
      return labels.sendFailed;
    };
    const handleResendAccountOtp = async () => {
      setErrorMessage(null);
      try {
        await sendAccountPhoneOtp(accessToken, phone);
      } catch (error: unknown) {
        if (mountedRef.current) setErrorMessage(accountSendErrorMessage(error));
        throw error;
      }
    };
    const retryAccountContact = async () => {
      setErrorMessage(null);
      setLoading(true);
      try {
        await completeContactStep(accessToken);
      } catch (error: unknown) {
        if (!mountedRef.current) return;
        if (error instanceof ApiError && error.code === "checkout.phone_required") {
          setUnverifiedAllowed(error.details.unverified_allowed === true);
          setNeedsPhone(true);
        } else {
          const fieldMessage = contactFieldMessageFromApiError(error, labels);
          setErrorMessage(fieldMessage ?? labels.saveFailed);
          if (fieldMessage) {
            setNeedsPhone(true);
          }
        }
      } finally {
        if (mountedRef.current) setLoading(false);
      }
    };

    if (needsPhone && phase === "otp") {
      return (
        <div className="space-y-4" data-testid="checkout-contact-verify-phone">
          {showIntro ? <ContactStepIntro labels={labels} /> : null}
          <OtpField
            value={code}
            onChange={setCode}
            onComplete={(value) => {
              void handleVerifyAccountOtp(value);
            }}
            disabled={loading}
            ariaLabel={labels.otpAria}
            getDigitAriaLabel={(index) =>
              labels.otpDigit.replace("{position}", String(index + 1)).replace("{total}", "6")
            }
          />
          {errorMessage ? (
            <p role="alert" className="text-center font-body text-sm text-danger">
              {errorMessage}
            </p>
          ) : null}
          <Button
            type="button"
            size="lg"
            className="w-full"
            loading={loading}
            loadingLabel={labels.loading}
            disabled={code.length !== 6}
            onClick={() => {
              void handleVerifyAccountOtp(code);
            }}
          >
            {labels.verifyOtp}
          </Button>
          <ResendCountdown
            cooldownSeconds={RESEND_COOLDOWN_SECONDS}
            onResend={handleResendAccountOtp}
            resendLabel={labels.resend}
            resendInLabel={labels.resendIn}
            loadingLabel={labels.loading}
          />
          <CodeNotArriving hint={labels.sayHiHint} linkLabel={labels.sayHiLink} />
          <Button
            type="button"
            variant="ghost"
            size="md"
            className="w-full"
            loadingLabel={labels.loading}
            onClick={() => {
              setPhase("phone");
              setCode("");
              setErrorMessage(null);
            }}
          >
            {labels.changePhone}
          </Button>
        </div>
      );
    }

    if (needsPhone && !unverifiedAllowed && !isPhoneOtpEnabled() && labels.codesOff) {
      // Pilot path (typed number, no code) is untouched: it only applies when unverifiedAllowed.
      return (
        <div className="space-y-4" data-testid="checkout-contact-codes-off">
          {showIntro ? <ContactStepIntro labels={labels} /> : null}
          <p role="status" className="font-body text-sm text-text-2">
            {labels.codesOff}
          </p>
        </div>
      );
    }

    if (needsPhone) {
      return (
        <div className="space-y-4" data-testid="checkout-contact-add-phone">
          {showIntro ? <ContactStepIntro labels={labels} /> : null}
          <p className="font-body text-sm text-text-2">
            {unverifiedAllowed ? (labels.needContactPhone ?? labels.needPhone) : labels.needPhone}
          </p>
          <form
            className="flex flex-col gap-4"
            onSubmit={(event) => void handleSaveAccountPhone(event)}
          >
            <FormField
              label={labels.phoneLabel}
              helpText={
                unverifiedAllowed ? (labels.contactOnlyNote ?? labels.phoneHelp) : labels.phoneHelp
              }
              errorMessage={errorMessage ?? undefined}
              required
              requiredMarker="*"
              asGroup
            >
              <div ref={phoneFieldRef} className="flex min-w-0 gap-2">
                <div className="w-24 shrink-0">
                  <Input
                    size="lg"
                    className="text-center font-mono"
                    value={countryCode}
                    readOnly
                    aria-label={labels.countryCode}
                  />
                </div>
                <Input
                  size="lg"
                  className="min-w-0 flex-1 font-mono"
                  type="tel"
                  inputMode="numeric"
                  autoComplete="tel-national"
                  placeholder={labels.phonePlaceholder}
                  aria-label={labels.nationalNumber}
                  aria-required
                  value={nationalNumber}
                  error={Boolean(errorMessage)}
                  onChange={(event) => {
                    setNationalNumber(normalizeNationalNumber(event.target.value));
                    setErrorMessage(null);
                  }}
                />
              </div>
            </FormField>
            {checkoutWhatsappOptIn}
            <Button
              type="submit"
              size="lg"
              className="w-full"
              loading={loading}
              loadingLabel={labels.loading}
            >
              {unverifiedAllowed ? (labels.saveContactPhone ?? labels.savePhone) : labels.sendOtp}
            </Button>
          </form>
        </div>
      );
    }

    return (
      <div className="space-y-2">
        {showIntro ? <h2 {...checkoutStepHeadingProps()}>{labels.title}</h2> : null}
        <p className="font-body text-sm text-text-2">{labels.skippedLoggedIn}</p>
        {errorMessage ? (
          <div className="space-y-3">
            <p role="alert" className="font-body text-sm text-danger">
              {errorMessage}
            </p>
            <Button
              type="button"
              size="lg"
              className="w-full"
              loading={loading}
              loadingLabel={labels.loading}
              onClick={() => void retryAccountContact()}
            >
              {labels.savePhone}
            </Button>
          </div>
        ) : null}
      </div>
    );
  }

  const handleSendOtp = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setErrorMessage(null);

    if (!nationalNumber.trim()) {
      setErrorMessage(labels.required);
      return;
    }
    if (!isValidZambianMobile(nationalNumber)) {
      setErrorMessage(labels.invalidPhone);
      return;
    }

    const e164 = formatE164(countryCode, nationalNumber);
    setLoading(true);
    try {
      const supabase = await getBrowserClient();
      const { error } = await supabase.auth.signInWithOtp({
        phone: e164,
        // This form signs in existing accounts only; it must never create one.
        options: { shouldCreateUser: false },
      });
      if (error) {
        if (labels.codeIfAccount && !isOfflineError(error) && !isCodeLimitError(error)) {
          // Auth refuses a number with no account. Go to the same code screen as for a number that has
          // one, so the page never tells the two apart. (A direct call to Supabase still can.)
          setPhone(e164);
          setAccountNotice(labels.codeIfAccount);
          setPhase("otp");
          return;
        }
        // The phone code limit sends no retry-after, so do not invent a wait; the text says what to do.
        setErrorMessage(
          isCodeLimitError(error) ? (labels.codeLimit ?? labels.sendFailed) : labels.sendFailed,
        );
        return;
      }
      // Same line after every send, accepted or refused, so the two screens match.
      setAccountNotice(labels.codeIfAccount ?? null);
      setPhone(e164);
      setPhase("otp");
    } catch {
      setErrorMessage(labels.sendFailed);
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyOtp = async (otpCode: string) => {
    // Same single-flight contract as the standalone OtpForm, for the same
    // reason: OtpField auto-submits on the sixth digit AND the Verify button
    // below can fire, while `loading` state only lands on the next render
    // commit — so a redundant interaction in that window would send a second
    // verifyOtp for one single-use code. The ref is synchronous, so acquiring
    // it before the first await actually closes the window.
    if (otpCode.length !== 6 || verifyingRef.current) {
      return;
    }
    verifyingRef.current = true;

    setErrorMessage(null);
    setLoading(true);

    try {
      let acceptedSession = acceptedSessionRef.current;
      const retryReconciliation = acceptedSession !== null;

      if (!acceptedSession) {
        const supabase = await getBrowserClient();
        const { data, error } = await supabase.auth.verifyOtp({
          phone,
          token: otpCode,
          type: "sms",
        });
        if (error) {
          const parsed = parseAuthError(error);
          if (parsed.code === "wrong_code") {
            setErrorMessage(labels.wrongCode);
          } else if (parsed.code === "expired") {
            setErrorMessage(labels.expired);
          } else if (parsed.code === "throttled" && parsed.retryAfterSeconds) {
            setErrorMessage(
              labels.throttled.replace("{seconds}", String(parsed.retryAfterSeconds)),
            );
          } else {
            setErrorMessage(labels.generic);
          }
          // Recoverable — let the buyer correct and resubmit the code.
          verifyingRef.current = false;
          setLoading(false);
          return;
        }
        acceptedSession = data.session;
        if (!acceptedSession?.access_token) {
          setErrorMessage(labels.generic);
          verifyingRef.current = false;
          setLoading(false);
          return;
        }

        // An auth event can already have remounted checkout for this identity.
        // Let that shell own contact/session requests; never resume stale work.
        if (!mountedRef.current) return;
        acceptedSessionRef.current = acceptedSession;
      }

      const readySession = await reconcileCustomerSession(acceptedSession, retryReconciliation);
      if (!mountedRef.current) return;
      if (!readySession?.access_token) throw new Error("auth.session_required");
      await completeContactStep(readySession.access_token, phone);
    } catch (error: unknown) {
      // Before acceptance this retries verification; after acceptance it
      // retries only merge/contact with the saved session token.
      verifyingRef.current = false;
      setLoading(false);
      const fieldMessage = contactFieldMessageFromApiError(error, labels);
      if (fieldMessage) {
        setPhase("phone");
        setCode("");
      }
      setErrorMessage(fieldMessage ?? labels.generic);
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
      options: { shouldCreateUser: false },
    });
    if (error) {
      if (!isCodeLimitError(error) && !isOfflineError(error) && labels.codeIfAccount) {
        // A refused number must look like any other: return normally, so the countdown restarts too.
        return;
      }
      setErrorMessage(
        isCodeLimitError(error) ? (labels.codeLimit ?? labels.sendFailed) : labels.sendFailed,
      );
      throw error;
    }
  };

  if (!isPhoneOtpEnabled() && labels.guestGate) {
    // Signed out and no code can be sent: the sign-in prompt is the way forward.
    return <GuestSignInPrompt locale={guestLocale()} labels={labels.guestGate} heading="h2" />;
  }

  if (phase === "phone") {
    return (
      <div className="space-y-4">
        {showIntro ? <ContactStepIntro labels={labels} /> : null}
        <form className="flex flex-col gap-4" onSubmit={(event) => void handleSendOtp(event)}>
          <FormField
            label={labels.phoneLabel}
            helpText={labels.phoneHelp}
            errorMessage={errorMessage ?? undefined}
            required
            requiredMarker="*"
            asGroup
          >
            {/* Size the prefix via a wrapper: field styles' `w-full` beats `w-24`. */}
            <div ref={phoneFieldRef} className="flex min-w-0 gap-2">
              <div className="w-24 shrink-0">
                <Input
                  size="lg"
                  className="text-center font-mono"
                  value={countryCode}
                  readOnly
                  aria-label={labels.countryCode}
                />
              </div>
              <Input
                size="lg"
                className="min-w-0 flex-1 font-mono"
                type="tel"
                inputMode="numeric"
                autoComplete="tel-national"
                placeholder={labels.phonePlaceholder}
                aria-label={labels.nationalNumber}
                aria-required
                value={nationalNumber}
                error={Boolean(errorMessage)}
                onChange={(event) => {
                  setNationalNumber(normalizeNationalNumber(event.target.value));
                  setErrorMessage(null);
                }}
              />
            </div>
          </FormField>
          {checkoutWhatsappOptIn}
          <Button
            type="submit"
            size="lg"
            className="w-full"
            loading={loading}
            loadingLabel={labels.loading}
          >
            {labels.sendOtp}
          </Button>
        </form>
        {errorMessage && labels.guestGate ? (
          // Same links for every failure, so the screen never says whether a number has an account.
          <GuestSignInLinks locale={guestLocale()} labels={labels.guestGate} />
        ) : null}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {showIntro ? <ContactStepIntro labels={labels} /> : null}
      <div className="flex flex-col gap-4">
        {accountNotice ? (
          <p className="font-body text-sm text-text" data-testid="checkout-code-if-account">
            {accountNotice}
          </p>
        ) : null}
        {accountNotice && labels.guestGate ? (
          <GuestSignInLinks locale={guestLocale()} labels={labels.guestGate} />
        ) : null}
        <OtpField
          value={code}
          onChange={setCode}
          onComplete={(value) => {
            void handleVerifyOtp(value);
          }}
          disabled={loading}
          ariaLabel={labels.otpAria}
          getDigitAriaLabel={(index) =>
            labels.otpDigit.replace("{position}", String(index + 1)).replace("{total}", "6")
          }
        />
        {errorMessage ? (
          <p role="alert" className="text-center font-body text-sm text-danger">
            {errorMessage}
          </p>
        ) : null}
        <Button
          type="button"
          size="lg"
          className="w-full"
          loading={loading}
          loadingLabel={labels.loading}
          disabled={code.length !== 6}
          onClick={() => {
            void handleVerifyOtp(code);
          }}
        >
          {labels.verifyOtp}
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
          other={{ href: otherSignInHref(), label: labels.otherSignIn }}
        />
        <Button
          type="button"
          variant="ghost"
          size="md"
          className="w-full"
          loadingLabel={labels.loading}
          onClick={() => {
            setPhase("phone");
            setCode("");
            setErrorMessage(null);
          }}
        >
          {labels.changePhone}
        </Button>
      </div>
    </div>
  );
}
