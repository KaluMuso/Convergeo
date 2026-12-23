"use client";

import { useTranslations } from "next-intl";

import { VendorHomeModuleCard } from "./vendor-home-module-card";

type VendorHomeModuleServicesProps = {
  locale: string;
  serviceCount: number | null;
};

export function VendorHomeModuleServices({ locale, serviceCount }: VendorHomeModuleServicesProps) {
  const t = useTranslations("vendor");
  const hasServices = serviceCount !== null && serviceCount > 0;
  const countLabel =
    serviceCount !== null && serviceCount > 0
      ? t("home.modules.services.count", { count: serviceCount })
      : null;

  return (
    <VendorHomeModuleCard
      data-testid="vendor-home-module-services"
      title={t(hasServices ? "home.modules.services.title" : "home.modules.services.emptyTitle")}
      body={t(hasServices ? "home.modules.services.body" : "home.modules.services.emptyBody")}
      ctaLabel={t(hasServices ? "home.modules.services.cta" : "home.modules.services.emptyCta")}
      ctaHref={hasServices ? `/${locale}/services` : `/${locale}/services/new`}
      countLabel={countLabel}
    />
  );
}
