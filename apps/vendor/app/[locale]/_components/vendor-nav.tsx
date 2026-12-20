"use client";

import { BottomNav, type BottomNavItem } from "@vergeo/ui/src/bottom-nav";
import { chromeClass } from "@vergeo/ui/src/chrome";
import { glassClass } from "@vergeo/ui/src/glass";
import { LcMenu } from "@vergeo/ui/src/lucide-icons";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useId, useMemo, useRef, useState } from "react";

import {
  applyVendorTypeNavOrdering,
  buildVendorMobilePrimaryForType,
} from "../../../lib/vendor-type-nav";
import { useVendorBusinessType } from "../../../lib/use-vendor-business-type";

import {
  buildVendorMobilePrimary,
  buildVendorMoreMenuGroups,
  filterVendorNavGroups,
  flattenVendorNavItems,
  isVendorMoreMenuActive,
  resolveVendorActiveItem,
  VENDOR_MORE_MENU_KEY,
  VENDOR_NAV_GROUPS,
  applyBusinessTypeNavPriority,
  vendorItemHref,
} from "./vendor-nav-config";
import { VendorNavIcon } from "./vendor-nav-icons";

import type { VendorNavCapabilities } from "../../../lib/nav-capabilities";
import type { BusinessType } from "../_lib/business-type";

type VendorNavProps = {
  locale: string;
  capabilities: VendorNavCapabilities;
  vendorTypeViews?: boolean;
  /** Null (the default) keeps the standard order (`vendor_business_types` flag). */
  businessType?: BusinessType | null;
};

function navLinkClass(active: boolean): string {
  return [
    "inline-flex min-h-11 w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm font-medium transition-colors duration-fast ease-std motion-reduce:transition-none",
    active ? "bg-primary/12 text-primary" : "text-text-2 hover:bg-bg-2 hover:text-text",
  ].join(" ");
}

/** Tailwind hooks on BottomNav descendants — keep labels fully visible at 360px. */
function vendorMobileBottomNavClassName(): string {
  return [
    chromeClass("bottom"),
    "[&_ul]:h-auto [&_ul]:min-h-14 [&_ul]:items-stretch [&_ul]:py-0.5",
    "[&_.v-bottom-nav__icon]:mx-auto [&_.v-bottom-nav__icon]:h-8 [&_.v-bottom-nav__icon]:w-auto",
    "[&_[data-testid=icon-tile]]:!size-7",
    "[&_a]:min-h-11 [&_a]:gap-0.5 [&_a]:justify-center [&_a]:py-0.5",
    "[&_a>span:last-child]:w-full [&_a>span:last-child]:max-w-full [&_a>span:last-child]:text-center [&_a>span:last-child]:leading-tight [&_a>span:last-child]:whitespace-normal",
  ].join(" ");
}

export function VendorNav({
  locale,
  capabilities,
  vendorTypeViews = false,
  businessType: serverBusinessType = null,
}: VendorNavProps) {
  const pathname = usePathname();
  const t = useTranslations("vendor");
  const typeViewsBusinessType = useVendorBusinessType(vendorTypeViews);
  const menuId = useId();
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const [menuOpen, setMenuOpen] = useState(false);

  const navGroups = useMemo(() => {
    const filtered = filterVendorNavGroups(capabilities, VENDOR_NAV_GROUPS);
    if (vendorTypeViews && typeViewsBusinessType) {
      return applyVendorTypeNavOrdering(filtered, typeViewsBusinessType);
    }
    return applyBusinessTypeNavPriority(filtered, serverBusinessType);
  }, [capabilities, serverBusinessType, typeViewsBusinessType, vendorTypeViews]);
  const moreMenuGroups = useMemo(() => buildVendorMoreMenuGroups(navGroups), [navGroups]);
  const visibleItems = useMemo(() => flattenVendorNavItems(navGroups), [navGroups]);
  const mobilePrimary = useMemo(() => {
    if (vendorTypeViews && typeViewsBusinessType) {
      return buildVendorMobilePrimaryForType(navGroups, typeViewsBusinessType);
    }
    return buildVendorMobilePrimary(navGroups);
  }, [navGroups, typeViewsBusinessType, vendorTypeViews]);

  const rest = pathname.replace(/^\/[^/]+/, "") || "/";
  const activeKey = resolveVendorActiveItem(rest, visibleItems);
  const moreActive = isVendorMoreMenuActive(rest, navGroups);

  useEffect(() => {
    setMenuOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!menuOpen) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setMenuOpen(false);
        menuButtonRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [menuOpen]);

  const mobileItems: BottomNavItem[] = mobilePrimary.map((key) => {
    if (key === VENDOR_MORE_MENU_KEY) {
      return {
        key,
        icon: <LcMenu className="h-6 w-6 shrink-0" duotone aria-hidden />,
        label: t("shell.nav.more"),
        href: "#",
        active: moreActive,
      };
    }
    const item = visibleItems.find((entry) => entry.key === key)!;
    return {
      key,
      icon: <VendorNavIcon itemKey={key} size={32} />,
      label: t(`shell.nav.${key}` as "shell.nav.home"),
      href: vendorItemHref(locale, item.href),
      active: activeKey === key,
    };
  });

  return (
    <>
      <nav
        aria-label={t("shell.nav.desktopAriaLabel")}
        className={`hidden w-56 shrink-0 lg:block ${chromeClass("side")}`}
      >
        <div className="sticky top-0 max-h-dvh overflow-y-auto px-3 py-4">
          {navGroups.map((group) => (
            <section key={group.key} className="mb-5 last:mb-0">
              <h2 className="mb-2 px-2 text-xs font-semibold uppercase tracking-wide text-text-3">
                {t(`shell.groups.${group.key}` as "shell.groups.operate")}
              </h2>
              <ul className="space-y-1">
                {group.items.map((item) => {
                  const href = vendorItemHref(locale, item.href);
                  const active = activeKey === item.key;
                  return (
                    <li key={item.key}>
                      <Link
                        href={href}
                        aria-current={active ? "page" : undefined}
                        className={navLinkClass(active)}
                      >
                        <VendorNavIcon itemKey={item.key} size={32} className="shrink-0" />
                        <span className="min-w-0 flex-1 leading-snug">
                          {t(`shell.nav.${item.key}` as "shell.nav.home")}
                        </span>
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </section>
          ))}
        </div>
      </nav>

      {mobileItems.length > 0 ? (
        <div className="lg:hidden">
          <BottomNav
            items={mobileItems}
            ariaLabel={t("shell.nav.ariaLabel")}
            LinkComponent={({ href, children, className, ...rest }) => {
              if (href === "#") {
                return (
                  <button
                    ref={menuButtonRef}
                    type="button"
                    className={className}
                    aria-expanded={menuOpen}
                    aria-controls={menuId}
                    onClick={() => setMenuOpen((open) => !open)}
                    {...rest}
                  >
                    {children}
                  </button>
                );
              }
              return (
                <Link href={href} className={className} {...rest}>
                  {children}
                </Link>
              );
            }}
            desktopHiddenClassName="lg:hidden"
            className={vendorMobileBottomNavClassName()}
          />
        </div>
      ) : null}

      {menuOpen && moreMenuGroups.length > 0 ? (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center bg-black/40 motion-reduce:transition-none lg:hidden"
          role="presentation"
          onClick={() => setMenuOpen(false)}
        >
          <div
            id={menuId}
            role="dialog"
            aria-modal="true"
            aria-labelledby={`${menuId}-title`}
            className={`max-h-[80dvh] w-full max-w-lg overflow-y-auto rounded-t-2xl p-4 ${glassClass("overlay")}`}
            onClick={(event) => event.stopPropagation()}
          >
            <header className="mb-4 flex items-center justify-between gap-2">
              <h2 id={`${menuId}-title`} className="text-base font-semibold text-text">
                {t("shell.moreMenu.title")}
              </h2>
              <button
                type="button"
                className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-md border border-border px-3 text-sm"
                onClick={() => setMenuOpen(false)}
              >
                {t("shell.moreMenu.close")}
              </button>
            </header>
            {moreMenuGroups.map((group) => (
              <section key={group.key} className="mb-4 last:mb-0">
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-text-3">
                  {t(`shell.groups.${group.key}` as "shell.groups.operate")}
                </h3>
                <ul className="grid grid-cols-2 gap-2">
                  {group.items.map((item) => {
                    const href = vendorItemHref(locale, item.href);
                    const active = activeKey === item.key;
                    return (
                      <li key={item.key}>
                        <Link
                          href={href}
                          aria-current={active ? "page" : undefined}
                          className={[
                            "inline-flex min-h-11 w-full items-center rounded-md border px-3 text-sm font-medium",
                            active
                              ? "border-primary bg-primary/10 text-primary"
                              : "border-border bg-bg text-text hover:border-primary",
                          ].join(" ")}
                          onClick={() => setMenuOpen(false)}
                        >
                          {t(`shell.nav.${item.key}` as "shell.nav.home")}
                        </Link>
                      </li>
                    );
                  })}
                </ul>
              </section>
            ))}
          </div>
        </div>
      ) : null}
    </>
  );
}
