"use client";

import { getBrowserClient } from "@vergeo/auth/browser-client-lazy";
import { Button } from "@vergeo/ui/src/button";
import { FormField } from "@vergeo/ui/src/form-field";
import { Input } from "@vergeo/ui/src/input";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import {
  DEFAULT_COUNTRY_CODE,
  formatE164,
  forwardableNextParam,
  isValidZambianMobile,
  normalizeNationalNumber,
  parseAuthError,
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
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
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

      if (error) {
        const parsed = parseAuthError(error);
        if (parsed.code === "throttled" && parsed.retryAfterSeconds) {
          setErrorMessage(labels.throttled.replace("{seconds}", String(parsed.retryAfterSeconds)));
        } else {
          setErrorMessage(labels.sendFailed);
        }
        return;
      }

      const params = new URLSearchParams({ phone });
      // Only a destination that already survives the post-auth sanitizer is
      // echoed forward; an external/absolute `next` is dropped here rather
      // than round-tripped through the OTP URL.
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
        setErrorMessage(labels.throttled.replace("{seconds}", String(retryAfter)));
        return;
      }
      setErrorMessage(labels.sendFailed);
    } finally {
      setLoading(false);
    }
  };

  return (
    <form className="flex w-full flex-col gap-4" onSubmit={(event) => void handleSubmit(event)}>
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
        errorMessage={errorMessage ?? undefined}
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
              error={Boolean(errorMessage)}
              onChange={(event) => {
                setNationalNumber(normalizeNationalNumber(event.target.value));
              }}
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
