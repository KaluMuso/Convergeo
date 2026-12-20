"use client";

import { chromeClass } from "@vergeo/ui/src/chrome";
import { ThemeToggle } from "@vergeo/ui/src/theme-toggle";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";

import { isVendorAuthSetupPath } from "../../../lib/password-recovery-path";
import { VendorTypeViewsProvider } from "../../../lib/vendor-type-views-context";

import { BusinessSwitcher } from "./business-switcher";
import { TrialBanner } from "./trial-banner";
import { VendorNav } from "./vendor-nav";
import { VendorNotificationBell } from "./vendor-notification-bell";

import type { VendorNavCapabilities } from "../../../lib/nav-capabilities";
import type { BusinessType } from "../_lib/business-type";

type VendorShellProps = {
  locale: string;
  capabilities: VendorNavCapabilities;
  vendorTypeViews?: boolean;
  businessType?: BusinessType | null;
  children: React.ReactNode;
};

/**
 * Authenticated vendor chrome. Login and Auth setup routes render bare children;
 * all other routes get a responsive shell (desktop sidebar + mobile bottom nav).
 */
export function VendorShell({
  locale,
  capabilities,
  vendorTypeViews = false,
  businessType = null,
  children,
}: VendorShellProps) {
  const pathname = usePathname();
  const tCommon = useTranslations("common");

  const rest = pathname.replace(/^\/[^/]+/, "") || "/";
  if (rest === "/login" || rest.startsWith("/login/") || isVendorAuthSetupPath(pathname)) {
    return <>{children}</>;
  }

  const isOnboarding = rest === "/onboarding" || rest.startsWith("/onboarding/");

  if (isOnboarding) {
    return (
      <div className="flex min-h-dvh flex-col">
        <header
          className={`sticky top-0 z-40 flex items-center justify-between px-4 py-2 ${chromeClass("top")}`}
        >
          <Link
            href={`/${locale}`}
            className="font-display text-base font-semibold text-display-ink"
          >
            {tCommon("app.name")}
          </Link>
          <span className="hidden lg:inline-flex" data-testid="vendor-theme-toggle-slot">
            <ThemeToggle
              label={tCommon("theme.label")}
              lightLabel={tCommon("theme.light")}
              darkLabel={tCommon("theme.dark")}
              systemLabel={tCommon("theme.system")}
            />
          </span>
        </header>
        <div className="flex-1">{children}</div>
      </div>
    );
  }

  return (
    <VendorTypeViewsProvider enabled={vendorTypeViews}>
      <div className="flex min-h-dvh flex-col">
        <header
          className={`sticky top-0 z-40 flex items-center justify-between px-4 py-2 ${chromeClass("top")}`}
        >
          <Link
            href={`/${locale}`}
            className="font-display text-base font-semibold text-display-ink"
          >
            {tCommon("app.name")}
          </Link>
          <div className="flex min-w-0 items-center gap-1">
            <BusinessSwitcher locale={locale} />
            <VendorNotificationBell locale={locale} />
            <span className="hidden lg:inline-flex" data-testid="vendor-theme-toggle-slot">
              <ThemeToggle
                label={tCommon("theme.label")}
                lightLabel={tCommon("theme.light")}
                darkLabel={tCommon("theme.dark")}
                systemLabel={tCommon("theme.system")}
              />
            </span>
          </div>
        </header>
        <TrialBanner />

        <div className="flex min-h-0 flex-1">
          <VendorNav
            locale={locale}
            capabilities={capabilities}
            vendorTypeViews={vendorTypeViews}
            businessType={businessType}
          />
          <div className="min-w-0 flex-1 overflow-x-hidden pb-[calc(3.5rem+env(safe-area-inset-bottom,0px))] lg:pb-0">
            {children}
          </div>
        </div>
      </div>
    </VendorTypeViewsProvider>
  );
}
