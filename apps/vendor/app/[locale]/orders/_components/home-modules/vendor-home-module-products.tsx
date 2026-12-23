"use client";

import { useTranslations } from "next-intl";

import { VendorHomeModuleCard } from "./vendor-home-module-card";

type VendorHomeModuleProductsProps = {
  locale: string;
  productCount: number | null;
};

export function VendorHomeModuleProducts({ locale, productCount }: VendorHomeModuleProductsProps) {
  const t = useTranslations("vendor");
  const hasProducts = productCount !== null && productCount > 0;
  const countLabel =
    productCount !== null && productCount > 0
      ? t("home.modules.products.count", { count: productCount })
      : null;

  return (
    <VendorHomeModuleCard
      data-testid="vendor-home-module-products"
      title={t(hasProducts ? "home.modules.products.title" : "home.modules.products.emptyTitle")}
      body={t(hasProducts ? "home.modules.products.body" : "home.modules.products.emptyBody")}
      ctaLabel={t(hasProducts ? "home.modules.products.cta" : "home.modules.products.emptyCta")}
      ctaHref={hasProducts ? `/${locale}/listings` : `/${locale}/listings/new`}
      countLabel={countLabel}
    />
  );
}
