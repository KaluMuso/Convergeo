"use client";

import { chromeClass } from "@vergeo/ui/src/chrome";
import { ThemeToggle } from "@vergeo/ui/src/theme-toggle";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";

import { isEventDoorPath } from "../../../lib/event-door-path";
import { isVendorAuthSetupPath } from "../../../lib/password-recovery-path";
import { VENDOR_MAIN_CONTENT_ID } from "../../../lib/vendor-chrome";

import { BusinessSwitcher } from "./business-switcher";
import { BusinessTypeProvider } from "./business-type-context";
import { TrialBanner } from "./trial-banner";
import { VendorNav } from "./vendor-nav";
import { VendorNavCapabilitiesProvider } from "./vendor-nav-capabilities-context";
import { VendorNotificationBell } from "./vendor-notification-bell";

import type { VendorNavCapabilities } from "../../../lib/nav-capabilities";
import type { BusinessType } from "../_lib/business-type";

type VendorShellProps = {
  locale: string;
  capabilities: VendorNavCapabilities;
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
  businessType = null,
  children,
}: VendorShellProps) {
  const pathname = usePathname();
  const tCommon = useTranslations("common");
  const tShell = useTranslations("vendor.shell");

  const rest = pathname.replace(/^\/[^/]+/, "") || "/";
  if (rest === "/login" || rest.startsWith("/login/") || isVendorAuthSetupPath(pathname)) {
    return <>{children}</>;
  }

  const isOnboarding = rest === "/onboarding" || rest.startsWith("/onboarding/");

  // Door staff may have no shop, so the scanner leaves out the shop menu and its requests.
  if (isOnboarding || isEventDoorPath(pathname)) {
    return (
      <div className="flex min-h-dvh flex-col">
        <header
          className={`sticky top-0 z-40 flex items-center gap-2 px-[max(1rem,env(safe-area-inset-left))] pr-[max(1rem,env(safe-area-inset-right))] pb-2 pt-[max(0.5rem,env(safe-area-inset-top))] ${chromeClass("top")}`}
        >
          <Link
            href={`/${locale}`}
            className="inline-flex min-h-11 min-w-11 shrink items-center font-display text-sm font-semibold text-display-ink focus-visible:outline-none focus-visible:shadow-focusRing sm:text-base"
          >
            <span className="block max-w-[5.5rem] truncate sm:max-w-none">
              {tCommon("app.name")}
            </span>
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
        <div className="flex-1">
          <VendorNavCapabilitiesProvider capabilities={capabilities}>
            {children}
          </VendorNavCapabilitiesProvider>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-dvh flex-col overflow-x-clip">
      <a
        href={`#${VENDOR_MAIN_CONTENT_ID}`}
        className="sr-only rounded bg-primary text-sm font-medium text-[var(--primary-btn-fg)] focus:not-sr-only focus:absolute focus:left-[max(1rem,env(safe-area-inset-left))] focus:top-[max(0.5rem,env(safe-area-inset-top))] focus:z-[100] focus:inline-flex focus:min-h-11 focus:items-center focus:px-4 focus:shadow-focusRing"
      >
        {tShell("skipToContent")}
      </a>
      <header
        className={`sticky top-0 z-40 flex items-center gap-2 px-[max(1rem,env(safe-area-inset-left))] pr-[max(1rem,env(safe-area-inset-right))] pb-2 pt-[max(0.5rem,env(safe-area-inset-top))] ${chromeClass("top")}`}
      >
        <Link
          href={`/${locale}`}
          className="inline-flex min-h-11 min-w-11 shrink items-center font-display text-sm font-semibold text-display-ink focus-visible:outline-none focus-visible:shadow-focusRing sm:text-base"
        >
          <span className="block max-w-[5.5rem] truncate sm:max-w-none">{tCommon("app.name")}</span>
        </Link>
        <div className="flex min-w-0 flex-1 items-center justify-end gap-0.5 sm:gap-1">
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

      <div className="flex min-h-0 flex-1 min-w-0">
        <VendorNav locale={locale} capabilities={capabilities} businessType={businessType} />
        <div
          id={VENDOR_MAIN_CONTENT_ID}
          tabIndex={-1}
          className="min-w-0 flex-1 overflow-x-hidden pb-[calc(4rem+env(safe-area-inset-bottom,0px))] outline-none lg:pb-0"
          data-vendor-main
        >
          <VendorNavCapabilitiesProvider capabilities={capabilities}>
            <BusinessTypeProvider value={businessType}>{children}</BusinessTypeProvider>
          </VendorNavCapabilitiesProvider>
        </div>
      </div>
    </div>
  );
}
