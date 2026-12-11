"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";

export type CustomerClipsSection = "queue" | "reports";

export function CustomerClipsSubnav({
  locale,
  active,
}: {
  locale: string;
  active: CustomerClipsSection;
}) {
  const t = useTranslations("admin.clips.customer.hub");

  const items: { key: CustomerClipsSection; href: string }[] = [
    { key: "queue", href: `/${locale}/clips/customer` },
    { key: "reports", href: `/${locale}/clips/customer/reports` },
  ];

  return (
    <nav
      aria-label={t("sectionsLabel")}
      className="flex flex-wrap gap-2"
      data-testid="customer-clips-subnav"
    >
      {items.map((item) => {
        const current = item.key === active;
        return (
          <Link
            key={item.key}
            href={item.href}
            aria-current={current ? "page" : undefined}
            className={[
              "inline-flex min-h-11 items-center rounded-md border px-3 text-sm font-medium",
              current
                ? "border-primary bg-surface text-primary"
                : "border-border bg-surface text-text hover:border-primary",
            ].join(" ")}
          >
            {t(item.key)}
          </Link>
        );
      })}
    </nav>
  );
}
