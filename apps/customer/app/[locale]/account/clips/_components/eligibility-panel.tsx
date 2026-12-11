"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";

import type {
  CustomerClipEligibility,
  EligibilityCheckCode,
} from "../../../../../lib/customer-clips/types";

const ORDERED_CHECKS: EligibilityCheckCode[] = [
  "signed_in",
  "phone_verified",
  "account_age",
  "consent_current",
  "not_suspended",
  "feature_enabled",
];

export function EligibilityPanel({
  eligibility,
  locale,
  onContinue,
  canContinue,
}: {
  eligibility: CustomerClipEligibility;
  locale: string;
  onContinue?: () => void;
  canContinue: boolean;
}) {
  const t = useTranslations("customerClips");

  return (
    <section data-testid="customer-clip-eligibility" className="flex flex-col gap-4">
      <header>
        <h2 className="text-h3 font-semibold text-text">{t("share.ineligibleTitle")}</h2>
        <p className="mt-1 text-sm text-muted">{t("share.ineligibleBody")}</p>
      </header>
      <ul className="flex flex-col gap-2">
        {ORDERED_CHECKS.map((code) => {
          const ok = eligibility.checks[code] === true;
          return (
            <li
              key={code}
              data-testid={`eligibility-check-${code}`}
              data-check-ok={ok ? "true" : "false"}
              className="flex items-start justify-between gap-2 rounded-2 border border-border bg-surface px-3 py-2 text-sm"
            >
              <span className={ok ? "text-success" : "text-text"}>
                {ok ? "✓ " : "○ "}
                {t(`eligibility.checks.${code}`)}
              </span>
              {!ok ? (
                <EligibilityAction code={code} locale={locale} onConsent={onContinue} />
              ) : null}
            </li>
          );
        })}
      </ul>
      {canContinue ? (
        <button
          type="button"
          data-testid="eligibility-continue"
          onClick={onContinue}
          className="tap min-h-11 w-fit rounded-full bg-primary px-4 py-2 text-sm font-medium text-[var(--primary-btn-fg)]"
        >
          {t("share.continue")}
        </button>
      ) : null}
    </section>
  );
}

function EligibilityAction({
  code,
  locale,
  onConsent,
}: {
  code: EligibilityCheckCode;
  locale: string;
  onConsent?: () => void;
}) {
  const t = useTranslations("customerClips");
  const label = t(`eligibility.action.${code}`);

  if (code === "signed_in") {
    return (
      <Link href={`/${locale}/auth/login`} className="text-sm font-medium text-primary underline">
        {label}
      </Link>
    );
  }
  if (code === "phone_verified") {
    return (
      <Link
        href={`/${locale}/account/profile`}
        className="text-sm font-medium text-primary underline"
      >
        {label}
      </Link>
    );
  }
  if (code === "consent_current") {
    return (
      <button
        type="button"
        onClick={onConsent}
        className="text-sm font-medium text-primary underline"
      >
        {label}
      </button>
    );
  }
  if (code === "feature_enabled") {
    return (
      <Link href={`/${locale}`} className="text-sm font-medium text-primary underline">
        {label}
      </Link>
    );
  }
  return <span className="text-xs text-muted">{label}</span>;
}
