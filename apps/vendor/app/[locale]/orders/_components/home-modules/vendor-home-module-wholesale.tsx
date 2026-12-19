"use client";

import { useTranslations } from "next-intl";

import { VendorHomeModuleCard } from "./vendor-home-module-card";

type VendorHomeModuleWholesaleProps = {
  locale: string;
  wholesaleCount: number | null;
};

export function VendorHomeModuleWholesale({
  locale,
  wholesaleCount,
}: VendorHomeModuleWholesaleProps) {
  const t = useTranslations("vendor");
  const hasWholesale = wholesaleCount !== null && wholesaleCount > 0;
  const countLabel =
    wholesaleCount !== null && wholesaleCount > 0
      ? t("home.modules.wholesale.count", { count: wholesaleCount })
      : null;

  return (
    <VendorHomeModuleCard
      data-testid="vendor-home-module-wholesale"
      title={t(hasWholesale ? "home.modules.wholesale.title" : "home.modules.wholesale.emptyTitle")}
      body={t(hasWholesale ? "home.modules.wholesale.body" : "home.modules.wholesale.emptyBody")}
      ctaLabel={t(hasWholesale ? "home.modules.wholesale.cta" : "home.modules.wholesale.emptyCta")}
      ctaHref={
        hasWholesale ? `/${locale}/listings?wholesale=1` : `/${locale}/listings/new#wholesale`
      }
      countLabel={countLabel}
    />
  );
}
