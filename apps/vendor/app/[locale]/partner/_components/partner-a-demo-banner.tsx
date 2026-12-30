"use client";

import { useTranslations } from "next-intl";

export function PartnerADemoBanner() {
  const t = useTranslations("vendor.partnerA");
  return (
    <p
      role="status"
      className="m-0 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-sm text-text"
    >
      {t("demoBanner")}
    </p>
  );
}
