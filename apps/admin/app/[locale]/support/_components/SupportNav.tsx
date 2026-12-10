"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useTranslations } from "next-intl";

type SupportNavProps = {
  active: "lookup" | "whatsapp";
};

export function SupportNav({ active }: SupportNavProps) {
  const t = useTranslations("admin.support.whatsapp.nav");
  const params = useParams();
  const locale = typeof params.locale === "string" ? params.locale : "en";
  const base = `/${locale}/support`;

  return (
    <nav className="mb-6 flex flex-wrap gap-2" aria-label={t("lookup")}>
      <Link
        href={base}
        className={`inline-flex min-h-11 items-center rounded-md border px-3 text-sm ${
          active === "lookup" ? "border-primary bg-primary-tint text-primary" : "border-border"
        }`}
      >
        {t("lookup")}
      </Link>
      <Link
        href={`${base}/whatsapp`}
        className={`inline-flex min-h-11 items-center rounded-md border px-3 text-sm ${
          active === "whatsapp" ? "border-primary bg-primary-tint text-primary" : "border-border"
        }`}
      >
        {t("whatsapp")}
      </Link>
    </nav>
  );
}
