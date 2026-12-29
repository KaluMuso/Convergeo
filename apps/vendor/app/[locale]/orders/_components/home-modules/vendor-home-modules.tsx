"use client";

import { useTranslations } from "next-intl";
import { useMemo, type CSSProperties } from "react";

import { VENDOR_HOME_ORDER_DOCK_CLEARANCE } from "../../../../../lib/vendor-chrome";
import {
  visibleVendorHomeModules,
  type VendorHomeModuleKey,
} from "../../../../../lib/vendor-home-module-visibility";
import { useVendorNavCapabilities } from "../../../_components/vendor-nav-capabilities-context";

import { VendorHomeModuleEvents } from "./vendor-home-module-events";
import { VendorHomeModuleProducts } from "./vendor-home-module-products";
import { VendorHomeModuleServices } from "./vendor-home-module-services";
import { VendorHomeModuleWholesale } from "./vendor-home-module-wholesale";

export type VendorHomeModuleCounts = {
  products: number | null;
  services: number | null;
  events: number | null;
  wholesale: number | null;
};

export type VendorHomeKycCapabilities = {
  wholesale: boolean;
  organiseEvents: boolean;
};

type VendorHomeModulesProps = {
  locale: string;
  kycCapabilities: VendorHomeKycCapabilities;
  counts: VendorHomeModuleCounts;
  /** Which module rails to render (defaults to all visible for current gates). */
  only?: VendorHomeModuleKey[];
};

export function VendorHomeModules({
  locale,
  kycCapabilities,
  counts,
  only,
}: VendorHomeModulesProps) {
  const t = useTranslations("vendor");
  const nav = useVendorNavCapabilities();

  const visible = useMemo(() => {
    const keys = visibleVendorHomeModules({
      nav: { services: nav.services, events: nav.events },
      kyc: kycCapabilities,
    });
    if (!only) {
      return keys;
    }
    return keys.filter((key) => only.includes(key));
  }, [kycCapabilities, nav.events, nav.services, only]);

  if (visible.length === 0) {
    return null;
  }

  return (
    <section
      aria-label={t("home.modules.ariaLabel")}
      className="flex flex-col gap-3 max-lg:pb-[var(--vendor-home-order-dock-clearance)]"
      style={
        {
          "--vendor-home-order-dock-clearance": VENDOR_HOME_ORDER_DOCK_CLEARANCE,
        } as CSSProperties
      }
      data-testid="vendor-home-modules"
    >
      {visible.includes("products") ? (
        <VendorHomeModuleProducts locale={locale} productCount={counts.products} />
      ) : null}
      {visible.includes("services") ? (
        <VendorHomeModuleServices locale={locale} serviceCount={counts.services} />
      ) : null}
      {visible.includes("events") ? (
        <VendorHomeModuleEvents locale={locale} eventCount={counts.events} />
      ) : null}
      {visible.includes("wholesale") ? (
        <VendorHomeModuleWholesale locale={locale} wholesaleCount={counts.wholesale} />
      ) : null}
    </section>
  );
}
