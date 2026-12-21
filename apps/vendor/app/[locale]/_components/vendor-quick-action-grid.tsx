"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { useMemo } from "react";

import {
  isVendorHomeModuleVisible,
  type VendorHomeModuleVisibilityInput,
} from "../../../lib/vendor-home-module-visibility";

import { useVendorNavCapabilities } from "./vendor-nav-capabilities-context";
import { VendorActionIcon, VendorQuickActionIcons } from "./vendor-nav-icons";

import type { VendorHomeKycCapabilities } from "../orders/_components/home-modules/vendor-home-modules";

type VendorQuickActionGridProps = {
  locale: string;
  kycCapabilities: VendorHomeKycCapabilities;
};

export function VendorQuickActionGrid({ locale, kycCapabilities }: VendorQuickActionGridProps) {
  const t = useTranslations("vendor");
  const nav = useVendorNavCapabilities();
  const visibility: VendorHomeModuleVisibilityInput = useMemo(
    () => ({
      nav: { services: nav.services, events: nav.events },
      kyc: kycCapabilities,
    }),
    [kycCapabilities, nav.events, nav.services],
  );

  const actions = [
    {
      key: "addProduct",
      href: `/${locale}/listings/new`,
      label: t("home.quickActions.addProduct"),
      show: true,
      ...VendorQuickActionIcons.product,
    },
    {
      key: "sellWholesale",
      href: `/${locale}/listings/new#wholesale`,
      label: t("home.quickActions.sellWholesale"),
      show: isVendorHomeModuleVisible("wholesale", visibility),
      ...VendorQuickActionIcons.product,
    },
    {
      key: "scan",
      href: `/${locale}/scan`,
      label: t("home.quickActions.scan"),
      show: isVendorHomeModuleVisible("events", visibility) && nav.scan,
      ...VendorQuickActionIcons.scan,
    },
    {
      key: "orders",
      href: `/${locale}/orders`,
      label: t("home.quickActions.orders"),
      show: true,
      ...VendorQuickActionIcons.orders,
    },
    {
      key: "payouts",
      href: `/${locale}/payouts`,
      label: t("home.quickActions.payouts"),
      show: true,
      ...VendorQuickActionIcons.payouts,
    },
    {
      key: "productQuestions",
      href: `/${locale}/questions`,
      label: t("home.quickActions.productQuestions"),
      show: isVendorHomeModuleVisible("products", visibility),
      ...VendorQuickActionIcons.questions,
    },
  ] as const;

  const visibleActions = actions.filter((action) => action.show);
  return (
    <section aria-label={t("home.quickActions.ariaLabel")} data-testid="vendor-home-quick-actions">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {visibleActions.map((action) => {
          const { Icon, hue } = action;
          return (
            <Link
              key={action.key}
              href={action.href}
              className={`card-lift press-scale flex min-h-[5.5rem] flex-col items-center justify-center gap-2 rounded-xl border border-border bg-surface p-3 text-center shadow-1 focus-visible:outline-none focus-visible:shadow-focusRing ${action.key === "payouts" ? "col-span-2 sm:col-span-1" : ""}`}
            >
              <VendorActionIcon hue={hue} size={48}>
                <Icon className="size-6" duotone aria-hidden />
              </VendorActionIcon>
              <span className="text-sm font-semibold text-text">{action.label}</span>
            </Link>
          );
        })}
      </div>
    </section>
  );
}
