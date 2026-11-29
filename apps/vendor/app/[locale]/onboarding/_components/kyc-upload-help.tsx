"use client";

import { useTranslations } from "next-intl";

import { MAX_KYC_DOC_BYTES } from "../_lib/kyc-image";

const DOC_KEYS = ["nrc", "selfie"] as const;

/**
 * Static KYC upload guidance — copy only; no changes to signing or validation.
 */
export function KycUploadHelp() {
  const t = useTranslations("vendor");
  const maxMb = (MAX_KYC_DOC_BYTES / 1_048_576).toFixed(0);

  return (
    <div
      className="flex flex-col gap-3 rounded-xl border border-border bg-bg-2 p-3 text-sm text-text-2"
      data-testid="kyc-upload-help"
    >
      <p className="text-sm font-semibold text-text">{t("onboarding.kyc.help.heading")}</p>
      <p>{t("onboarding.kyc.help.privacy")}</p>
      <p>{t("onboarding.kyc.help.formats", { maxMb })}</p>
      <p>{t("onboarding.kyc.help.goodScan")}</p>
      <p>{t("onboarding.kyc.help.rejected")}</p>

      <dl className="m-0 flex flex-col gap-3">
        {DOC_KEYS.map((key) => (
          <div key={key}>
            <dt className="text-sm font-medium text-text">
              {t(`onboarding.kyc.help.docs.${key}.title`)}
            </dt>
            <dd className="mt-0.5">{t(`onboarding.kyc.help.docs.${key}.body`)}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
