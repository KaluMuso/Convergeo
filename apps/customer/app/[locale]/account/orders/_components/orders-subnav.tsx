"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";

type OrdersSubnavProps = {
  locale: string;
  awaitingCount?: number;
};

export function OrdersSubnav({ locale, awaitingCount = 0 }: OrdersSubnavProps) {
  const pathname = usePathname() ?? "";
  const t = useTranslations("account.orders.tabs");

  const allHref = `/${locale}/account/orders`;
  const toPayHref = `/${locale}/account/orders/to-pay`;
  const onToPay = pathname.startsWith(toPayHref);

  return (
    <nav className="mb-4 flex flex-wrap gap-2" aria-label={t("aria")}>
      <Link
        href={allHref}
        className={[
          "inline-flex min-h-11 items-center rounded px-4 text-sm font-medium",
          !onToPay
            ? "bg-primary text-surface"
            : "border border-border bg-surface text-text hover:bg-bg-2",
        ].join(" ")}
        data-testid="orders-tab-all"
      >
        {t("all")}
      </Link>
      <Link
        href={toPayHref}
        className={[
          "inline-flex min-h-11 items-center rounded px-4 text-sm font-medium",
          onToPay
            ? "bg-primary text-surface"
            : "border border-border bg-surface text-text hover:bg-bg-2",
        ].join(" ")}
        data-testid="orders-tab-to-pay"
      >
        {t("toPay")}
        {awaitingCount > 0 ? (
          <span
            className="ml-2 rounded-full bg-primary/15 px-2 py-0.5 text-xs text-primary"
            data-testid="orders-tab-to-pay-badge"
          >
            {awaitingCount}
          </span>
        ) : null}
      </Link>
    </nav>
  );
}
