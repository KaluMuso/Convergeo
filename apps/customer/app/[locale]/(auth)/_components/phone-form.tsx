"use client";

import { getBrowserClient } from "@vergeo/auth/browser-client-lazy";
import { Button } from "@vergeo/ui/src/button";
import { FormField } from "@vergeo/ui/src/form-field";
import { Input } from "@vergeo/ui/src/input";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { visibleAuthFieldError } from "./auth-deferred-errors";
import {
  DEFAULT_COUNTRY_CODE,
  formatE164,
  forwardableNextParam,
  isCodeLimitError,
  isValidZambianMobile,
  normalizeNationalNumber,
  parseRetryAfterFromResponse,
} from "./auth-utils";

type PhoneFormLabels = {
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
  /** Shown when the code limit is hit (3 codes per 10 minutes); falls back to sendFailed. */
  codeLimit?: string;
  throttled: string;
};

type PhoneFormProps = {
  locale: string;
  labels: PhoneFormLabels;
  otpPath: string;
  mode?: "login" | "signup";
  /** When set with `onEmailFallback`, renders a real control in the help line. */
  emailFallbackLabel?: string;
  onEmailFallback?: () => void;
  /**
   * Destination the visitor was bounced here from (middleware's
   * `/{locale}/login?next=…`). Carried into the OTP URL so phone login lands
   * where email/OAuth already do — the OTP page reads it back and hands it to
   * `navigateAfterPortalAuth`, which re-sanitizes it before redirecting.
   */
  nextParam?: string | null;
};

export function PhoneForm({
  locale,
  labels,
  otpPath,
  mode = "login",
  nextParam,
  emailFallbackLabel,
  onEmailFallback,
}: PhoneFormProps) {
  const router = useRouter();
  const [countryCode] = useState(DEFAULT_COUNTRY_CODE);
  const [nationalNumber, setNationalNumber] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [submitAttempted, setSubmitAttempted] = useState(false);
  const [phoneTouched, setPhoneTouched] = useState(false);
  const [loading, setLoading] = useState(false);

  const phoneMissing = !nationalNumber.trim();
  const phoneRequiredError = visibleAuthFieldError({
    invalid: phoneMissing,
    submitAttempted,
    touched: phoneTouched,
    message: labels.required,
  });
  const phoneFormatError =
    submitAttempted && nationalNumber.trim() && !isValidZambianMobile(nationalNumber)
      ? labels.invalidPhone
      : undefined;
  const phoneError = phoneFormatError ?? phoneRequiredError ?? formError ?? undefined;

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFormError(null);
    setSubmitAttempted(true);

    if (!nationalNumber.trim()) {
      return;
    }

    if (!isValidZambianMobile(nationalNumber)) {
      return;
    }

    const phone = formatE164(countryCode, nationalNumber);
    setLoading(true);

    try {
      const supabase = await getBrowserClient();
      const { error } = await supabase.auth.signInWithOtp({
        phone,
        options: {
          shouldCreateUser: mode === "signup",
        },
      });

      // Sign-in refuses a number with no account. Show the same code page as for a number that has one,
      // so this page does not tell the two apart. A code limit and a lost connection keep their messages.
      const neutralRefusal =
        mode === "login" &&
        Boolean(error) &&
        !isCodeLimitError(error) &&
        (error as { status?: number }).status !== 0;

      if (error && !neutralRefusal) {
        // The WhatsApp sign-in code limit is 3 codes per 10 minutes and Auth gives no retry-after,
        // so a "wait 60 seconds" count would be wrong. codeLimit says to wait and points to email or Google.
        setFormError(
          isCodeLimitError(error) ? (labels.codeLimit ?? labels.sendFailed) : labels.sendFailed,
        );
        return;
      }

      const params = new URLSearchParams({ phone });
      if (mode === "login") {
        params.set("flow", "signin");
      }
      const forwardNext = forwardableNextParam(locale, nextParam);
      if (forwardNext) {
        params.set("next", forwardNext);
      }
      router.push(`/${locale}${otpPath}?${params.toString()}`);
    } catch (response) {
      if (response instanceof Response && response.status === 429) {
        let body: unknown;
        try {
          body = await response.json();
        } catch {
          body = undefined;
        }
        const retryAfter = parseRetryAfterFromResponse(response, body) ?? 60;
        setFormError(labels.throttled.replace("{seconds}", String(retryAfter)));
        return;
      }
      setFormError(labels.sendFailed);
    } finally {
      setLoading(false);
    }
  };

  return (
    <form
      className="flex w-full flex-col gap-4"
      noValidate
      onSubmit={(event) => void handleSubmit(event)}
    >
      <FormField
        label={labels.phoneLabel}
        helpText={
          onEmailFallback && emailFallbackLabel ? (
            <>
              {labels.phoneHelp}{" "}
              <button
                type="button"
                className="font-medium text-primary underline-offset-2 hover:underline"
                onClick={onEmailFallback}
              >
                {emailFallbackLabel}
              </button>
            </>
          ) : (
            labels.phoneHelp
          )
        }
        errorMessage={phoneError}
        required
        requiredMarker="*"
        asGroup
      >
        <div className="flex gap-2">
          <div className="w-24 shrink-0">
            <Input
              size="lg"
              className="text-center font-mono"
              value={countryCode}
              readOnly
              aria-label={labels.countryCode}
            />
          </div>
          <div className="min-w-0 flex-1">
            <Input
              size="lg"
              className="font-mono"
              type="tel"
              inputMode="numeric"
              autoComplete="tel-national"
              placeholder={labels.phonePlaceholder}
              aria-label={labels.nationalNumber}
              aria-required
              value={nationalNumber}
              error={Boolean(phoneError)}
              onChange={(event) => {
                setNationalNumber(normalizeNationalNumber(event.target.value));
              }}
              onBlur={() => setPhoneTouched(true)}
            />
          </div>
        </div>
      </FormField>

      <Button
        type="submit"
        size="lg"
        className="w-full"
        loading={loading}
        loadingLabel={labels.loading}
      >
        {labels.submit}
      </Button>
    </form>
  );
}
