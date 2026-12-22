"use client";

import { getBrowserClient } from "@vergeo/auth/browser-client-lazy";
import { ApiError, createApiClient } from "@vergeo/config";
import { Button } from "@vergeo/ui/src/button";
import { FormField } from "@vergeo/ui/src/form-field";
import { Input } from "@vergeo/ui/src/input";
import { OtpField } from "@vergeo/ui/src/otp-field";
import { useRouter } from "next/navigation";
import { useRef, useState, type FormEvent } from "react";

import {
  DEFAULT_COUNTRY_CODE,
  formatE164,
  isValidZambianMobile,
  normalizeNationalNumber,
  parseAuthError,
  RESEND_COOLDOWN_SECONDS,
} from "../../(auth)/_components/auth-utils";
import { ResendCountdown } from "../../(auth)/_components/resend-countdown";
import { getApiBaseUrl } from "../../../../lib/api-base-url";

export type ProfilePhoneLabels = {
  phoneLabel: string;
  phoneHelp: string;
  phoneAddHelp: string;
  phoneAdd: string;
  phoneChange: string;
  phoneCancel: string;
  phoneCountryCode: string;
  phoneNational: string;
  phonePlaceholder: string;
  phoneSendOtp: string;
  phoneVerifyOtp: string;
  phoneOtpAria: string;
  phoneOtpDigit: string;
  phoneResend: string;
  phoneResendIn: string;
  phoneLoading: string;
  phoneRequired: string;
  phoneInvalid: string;
  phoneTaken: string;
  phoneSendFailed: string;
  phoneSmsUnavailable: string;
  phoneWrongCode: string;
  phoneExpired: string;
  phoneThrottled: string;
  phoneGeneric: string;
  phoneSaved: string;
};

type ProfilePhoneProps = {
  accessToken: string;
  currentPhone: string | null;
  labels: ProfilePhoneLabels;
};

/**
 * Add or change the account phone with a one-time WhatsApp code (Supabase phone-change via the send-sms hook).
 * The number is only stored once Auth confirms it; nothing typed here is saved directly.
 */
export function ProfilePhone({ accessToken, currentPhone, labels }: ProfilePhoneProps) {
  const router = useRouter();
  const [editing, setEditing] = useState(false);
  const [phase, setPhase] = useState<"phone" | "otp">("phone");
  const [nationalNumber, setNationalNumber] = useState("");
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const verifyingRef = useRef(false);
  /** Auth accepted the code; only the profile sync may still need a retry. */
  const codeAcceptedRef = useRef(false);

  const api = () => createApiClient({ baseUrl: getApiBaseUrl(), getToken: () => accessToken });

  const sendOtp = async (e164: string) => {
    await api().request("/checkout/steps/contact/phone-otp", {
      method: "POST",
      body: JSON.stringify({ phone: e164 }),
    });
  };

  const sendErrorMessage = (err: unknown): string => {
    if (err instanceof ApiError) {
      if (err.code === "checkout.phone_invalid") return labels.phoneInvalid;
      if (err.code === "checkout.phone_taken") return labels.phoneTaken;
      if (err.code === "checkout.phone_otp_failed") return labels.phoneSmsUnavailable;
      if (err.code === "rate_limited") {
        const wait = Number(err.details.retry_after);
        if (Number.isFinite(wait) && wait > 0) {
          return labels.phoneThrottled.replace("{seconds}", String(Math.ceil(wait)));
        }
      }
    }
    return labels.phoneSendFailed;
  };

  const reset = () => {
    codeAcceptedRef.current = false;
    setEditing(false);
    setPhase("phone");
    setNationalNumber("");
    setCode("");
    setError(null);
  };

  const handleSend = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    if (!nationalNumber.trim()) {
      setError(labels.phoneRequired);
      return;
    }
    if (!isValidZambianMobile(nationalNumber)) {
      setError(labels.phoneInvalid);
      return;
    }
    const e164 = formatE164(DEFAULT_COUNTRY_CODE, nationalNumber);
    setLoading(true);
    try {
      await sendOtp(e164);
      setPhone(e164);
      setPhase("otp");
    } catch (err: unknown) {
      setError(sendErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const handleVerify = async (otpCode: string) => {
    if (otpCode.length !== 6 || verifyingRef.current) return;
    verifyingRef.current = true;
    setError(null);
    setLoading(true);
    try {
      if (!codeAcceptedRef.current) {
        const supabase = await getBrowserClient();
        const { error: authError } = await supabase.auth.verifyOtp({
          phone,
          token: otpCode,
          type: "phone_change",
        });
        if (authError) {
          const parsed = parseAuthError(authError);
          if (parsed.code === "wrong_code") setError(labels.phoneWrongCode);
          else if (parsed.code === "expired") setError(labels.phoneExpired);
          else if (parsed.code === "throttled" && parsed.retryAfterSeconds) {
            setError(labels.phoneThrottled.replace("{seconds}", String(parsed.retryAfterSeconds)));
          } else setError(labels.phoneGeneric);
          return;
        }
        // The code is single-use: from here a failure retries only the profile sync.
        codeAcceptedRef.current = true;
      }
      // The server reads the confirmed number from the account; we send none.
      await api().request("/checkout/steps/contact", {
        method: "POST",
        body: "{}",
      });
      codeAcceptedRef.current = false;
      setSaved(true);
      reset();
      router.refresh();
    } catch {
      setError(labels.phoneGeneric);
    } finally {
      verifyingRef.current = false;
      setLoading(false);
    }
  };

  if (!editing) {
    return (
      <div className="space-y-2" data-testid="profile-phone">
        <FormField
          label={labels.phoneLabel}
          helpText={currentPhone ? labels.phoneHelp : labels.phoneAddHelp}
        >
          <Input value={currentPhone ?? ""} disabled readOnly aria-readonly="true" />
        </FormField>
        {saved ? (
          <p className="text-sm text-success" role="status">
            {labels.phoneSaved}
          </p>
        ) : null}
        <Button
          type="button"
          variant="ghost"
          loadingLabel={labels.phoneLoading}
          onClick={() => {
            setSaved(false);
            setEditing(true);
          }}
        >
          {currentPhone ? labels.phoneChange : labels.phoneAdd}
        </Button>
      </div>
    );
  }

  if (phase === "otp") {
    return (
      <div className="space-y-4" data-testid="profile-phone-otp">
        <OtpField
          value={code}
          onChange={setCode}
          onComplete={(value) => void handleVerify(value)}
          disabled={loading}
          ariaLabel={labels.phoneOtpAria}
          getDigitAriaLabel={(index) =>
            labels.phoneOtpDigit.replace("{position}", String(index + 1)).replace("{total}", "6")
          }
        />
        {error ? (
          <p role="alert" className="text-center font-body text-sm text-danger">
            {error}
          </p>
        ) : null}
        <Button
          type="button"
          className="w-full"
          loading={loading}
          loadingLabel={labels.phoneLoading}
          disabled={code.length !== 6}
          onClick={() => void handleVerify(code)}
        >
          {labels.phoneVerifyOtp}
        </Button>
        <ResendCountdown
          cooldownSeconds={RESEND_COOLDOWN_SECONDS}
          onResend={async () => {
            try {
              setError(null);
              await sendOtp(phone);
            } catch (err: unknown) {
              setError(sendErrorMessage(err));
            }
          }}
          resendLabel={labels.phoneResend}
          resendInLabel={labels.phoneResendIn}
          loadingLabel={labels.phoneLoading}
        />
        <Button
          type="button"
          variant="ghost"
          className="w-full"
          loadingLabel={labels.phoneLoading}
          onClick={reset}
        >
          {labels.phoneCancel}
        </Button>
      </div>
    );
  }

  return (
    <form
      className="space-y-4"
      data-testid="profile-phone-form"
      onSubmit={(event) => void handleSend(event)}
    >
      <FormField
        label={labels.phoneLabel}
        helpText={labels.phoneAddHelp}
        errorMessage={error ?? undefined}
        asGroup
      >
        <div className="flex min-w-0 gap-2">
          <div className="w-24 shrink-0">
            <Input
              className="text-center font-mono"
              value={DEFAULT_COUNTRY_CODE}
              readOnly
              aria-label={labels.phoneCountryCode}
            />
          </div>
          <Input
            className="min-w-0 flex-1 font-mono"
            type="tel"
            inputMode="numeric"
            autoComplete="tel-national"
            placeholder={labels.phonePlaceholder}
            aria-label={labels.phoneNational}
            value={nationalNumber}
            error={Boolean(error)}
            onChange={(event) => {
              setNationalNumber(normalizeNationalNumber(event.target.value));
              setError(null);
            }}
          />
        </div>
      </FormField>
      <div className="flex gap-2">
        <Button type="submit" loading={loading} loadingLabel={labels.phoneLoading}>
          {labels.phoneSendOtp}
        </Button>
        <Button type="button" variant="ghost" loadingLabel={labels.phoneLoading} onClick={reset}>
          {labels.phoneCancel}
        </Button>
      </div>
    </form>
  );
}
