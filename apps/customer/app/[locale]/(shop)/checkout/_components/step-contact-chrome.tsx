"use client";

import { Input } from "@vergeo/ui/src/input";

import { DEFAULT_COUNTRY_CODE } from "../../../(auth)/_components/auth-utils";
import { checkoutStepHeadingProps } from "../../../../../lib/focus-checkout-step";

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
  changePhone: string;
  loading: string;
  required: string;
  invalidPhone: string;
  sendFailed: string;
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
  needContactPhone?: string;
  contactOnlyNote?: string;
  saveContactPhone?: string;
  whatsappOptIn: string;
  whatsappStopHint: string;
};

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
