"use client";

import { useTranslations } from "next-intl";

import { VendorHomeModuleCard } from "./vendor-home-module-card";

type VendorHomeModuleEventsProps = {
  locale: string;
  eventCount: number | null;
};

export function VendorHomeModuleEvents({ locale, eventCount }: VendorHomeModuleEventsProps) {
  const t = useTranslations("vendor");
  const hasEvents = eventCount !== null && eventCount > 0;
  const countLabel =
    eventCount !== null && eventCount > 0
      ? t("home.modules.events.count", { count: eventCount })
      : null;

  return (
    <VendorHomeModuleCard
      data-testid="vendor-home-module-events"
      title={t(hasEvents ? "home.modules.events.title" : "home.modules.events.emptyTitle")}
      body={t(hasEvents ? "home.modules.events.body" : "home.modules.events.emptyBody")}
      ctaLabel={t(hasEvents ? "home.modules.events.cta" : "home.modules.events.emptyCta")}
      ctaHref={hasEvents ? `/${locale}/events` : `/${locale}/events/new`}
      countLabel={countLabel}
    />
  );
}
