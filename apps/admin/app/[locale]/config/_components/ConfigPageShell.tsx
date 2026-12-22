import { glassClass } from "@vergeo/ui/src/glass";
import Link from "next/link";

import { getAdminTranslator } from "../../../../lib/admin-translator";
import { AdminPage } from "../../_components/admin-page";

type ConfigPageShellProps = {
  locale: string;
  active:
    | "commissions"
    | "delivery-zones"
    | "area-pricing"
    | "platform"
    | "flags"
    | "categories"
    | "vendor-plans"
    | "busy-mode"
    | "platform-tpin";
  titleKey: string;
  subtitleKey: string;
  /** Sticky frosted tab bar (glass bar tokens); forms below stay solid. */
  glassStickyNav?: boolean;
  children: React.ReactNode;
};

const TABS = [
  { slug: "commissions", key: "commissions" },
  { slug: "delivery-zones", key: "deliveryZones" },
  { slug: "area-pricing", key: "areaPricing" },
  { slug: "platform", key: "platform" },
  { slug: "flags", key: "flags" },
  { slug: "categories", key: "categories" },
  { slug: "vendor-plans", key: "vendorPlans" },
  { slug: "busy-mode", key: "busyMode" },
  { slug: "platform-tpin", key: "platformTpin" },
] as const;

export async function ConfigPageShell({
  locale,
  active,
  titleKey,
  subtitleKey,
  glassStickyNav = false,
  children,
}: ConfigPageShellProps) {
  const t = await getAdminTranslator(locale, "admin.config");

  const tabNav = (
    <nav
      aria-label={t("title")}
      className={glassStickyNav ? "admin-segmented !border-b-0 !pb-0" : "admin-segmented"}
    >
      {TABS.map((tab) => {
        const href = `/${locale}/config/${tab.slug}`;
        const isActive = tab.slug === active;
        return (
          <Link
            key={tab.slug}
            href={href}
            aria-current={isActive ? "page" : undefined}
            className={isActive ? "is-active" : "border border-transparent text-text"}
          >
            {t(`nav.${tab.key}`)}
          </Link>
        );
      })}
    </nav>
  );

  return (
    <AdminPage title={t(titleKey)} subtitle={t(subtitleKey)}>
      {glassStickyNav ? (
        <div
          className={`sticky top-0 z-10 -mx-3 mb-4 px-3 py-2 sm:-mx-4 sm:px-4 ${glassClass("bar")}`}
          data-testid="config-glass-sticky-nav"
        >
          {tabNav}
        </div>
      ) : (
        tabNav
      )}

      {children}
    </AdminPage>
  );
}
