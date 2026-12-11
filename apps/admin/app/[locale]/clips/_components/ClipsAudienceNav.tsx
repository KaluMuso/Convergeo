"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";

export type ClipsAudience = "vendor" | "customer";

/**
 * Vendor vs customer moderation tabs. The customer tab is rendered only when
 * `clips_customer` is on so the surface stays invisible while dark-launched.
 */
export function ClipsAudienceNav({
  locale,
  audience,
  customerEnabled,
}: {
  locale: string;
  audience: ClipsAudience;
  customerEnabled: boolean;
}) {
  const t = useTranslations("admin.clips.hub");

  const tabs: { key: ClipsAudience; href: string }[] = [
    { key: "vendor", href: `/${locale}/clips` },
  ];
  if (customerEnabled) {
    tabs.push({ key: "customer", href: `/${locale}/clips/customer` });
  }

  return (
    <nav
      aria-label={t("audienceLabel")}
      className="admin-segmented"
      data-testid="clips-audience-nav"
    >
      {tabs.map((tab) => {
        const current = tab.key === audience;
        return (
          <Link
            key={tab.key}
            href={tab.href}
            aria-current={current ? "page" : undefined}
            data-testid={`clips-audience-${tab.key}`}
          >
            {t(tab.key)}
          </Link>
        );
      })}
    </nav>
  );
}
