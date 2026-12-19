"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";

import type { VendorBusinessType } from "../../../../lib/vendor-business-type";

type VendorTypeHomePanelProps = {
  locale: string;
  type: VendorBusinessType;
};

type PanelLink = { href: string; labelKey: string };

const PANEL_LINKS: Record<VendorBusinessType, PanelLink[]> = {
  shop: [
    { href: "/listings", labelKey: "stock" },
    { href: "/orders", labelKey: "orders" },
  ],
  wholesaler: [
    { href: "/listings", labelKey: "tiers" },
    { href: "/offers", labelKey: "moq" },
    { href: "/rfq", labelKey: "quotes" },
    { href: "/source", labelKey: "buyers" },
  ],
  service_provider: [
    { href: "/services", labelKey: "calendar" },
    { href: "/rfq", labelKey: "quotes" },
    { href: "/jobs", labelKey: "jobs" },
  ],
  event_organiser: [
    { href: "/events", labelKey: "sales" },
    { href: "/scan", labelKey: "checkIn" },
  ],
  transporter: [
    { href: "/jobs", labelKey: "board" },
    { href: "/payouts", labelKey: "cash" },
  ],
  institution: [
    { href: "/listings", labelKey: "catalog" },
    { href: "/profile", labelKey: "profile" },
  ],
};

export function VendorTypeHomePanel({ locale, type }: VendorTypeHomePanelProps) {
  const t = useTranslations("vendor.home.typeViews");
  const links = PANEL_LINKS[type];

  return (
    <section
      className="rounded-2xl border border-border bg-surface p-4"
      data-testid={`vendor-type-home-${type}`}
    >
      <p className="text-xs font-medium uppercase tracking-wide text-text-3">
        {t("eyebrow", { type: t(`types.${type}`) })}
      </p>
      <h2 className="mt-1 text-sm font-semibold text-text">{t(`${type}.heading`)}</h2>
      <p className="mt-1 text-sm text-text-2">{t(`${type}.body`)}</p>
      <ul className="mt-3 flex flex-col gap-2">
        {links.map((link) => (
          <li key={link.labelKey}>
            <Link
              className="inline-flex min-h-11 w-full items-center justify-center rounded-xl border border-border bg-bg-2 px-4 text-sm font-semibold text-text"
              href={`/${locale}${link.href}`}
            >
              {t(`${type}.links.${link.labelKey}`)}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
