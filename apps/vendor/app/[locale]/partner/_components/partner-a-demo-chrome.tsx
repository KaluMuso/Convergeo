"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";

import { usePartnerADemo } from "../_lib/partner-a-demo-context";
import { PARTNER_OFFICE_LABEL, type PartnerOfficeId } from "../_lib/partner-a-demo-model";

import { PartnerADemoBanner } from "./partner-a-demo-banner";

const SUB_ROUTES = [
  { suffix: "", key: "parcels" as const },
  { suffix: "/receive", key: "receive" as const },
  { suffix: "/send", key: "send" as const },
  { suffix: "/handover", key: "handover" as const },
  { suffix: "/report", key: "report" as const },
  { suffix: "/manager", key: "manager" as const },
];

export function PartnerADemoChrome({
  locale,
  children,
}: {
  locale: string;
  children: React.ReactNode;
}) {
  const t = useTranslations("vendor.partnerA");
  const pathname = usePathname();
  const { office, setOffice, transferDemo } = usePartnerADemo();
  const base = `/${locale}/partner`;

  return (
    <div className="ds-container flex min-w-0 flex-col gap-4 py-4">
      <PartnerADemoBanner />
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <p className="m-0 font-display text-lg font-semibold text-display-ink">{t("title")}</p>
        <label className="flex min-h-11 flex-col gap-1 text-sm text-text-2 sm:flex-row sm:items-center sm:gap-2">
          <span>{t("officeLabel")}</span>
          <select
            className="min-h-11 min-w-[12rem] rounded-lg border border-border bg-surface px-3 text-text"
            value={office}
            onChange={(e) => setOffice(e.target.value as PartnerOfficeId)}
            data-testid="partner-a-office-select"
          >
            {(Object.keys(PARTNER_OFFICE_LABEL) as PartnerOfficeId[]).map((id) => (
              <option key={id} value={id}>
                {PARTNER_OFFICE_LABEL[id]}
              </option>
            ))}
          </select>
        </label>
      </div>
      <nav aria-label={t("subNavAria")} className="flex gap-1 overflow-x-auto pb-1">
        {SUB_ROUTES.map((route) => {
          const href = `${base}${route.suffix}`;
          const active = pathname === href;
          const crossesCameraPolicy =
            (pathname === `${base}/receive`) !== (route.key === "receive");
          const Tab = crossesCameraPolicy ? "a" : Link;
          return (
            <Tab
              key={route.key}
              aria-current={active ? "page" : undefined}
              onClick={(event) => {
                if (
                  crossesCameraPolicy &&
                  !event.metaKey &&
                  !event.ctrlKey &&
                  !event.shiftKey &&
                  !event.altKey
                ) {
                  transferDemo(href);
                }
              }}
              href={href}
              className={`inline-flex min-h-11 shrink-0 items-center rounded-lg px-3 text-sm font-medium ${
                active
                  ? "bg-primary text-[color:var(--primary-btn-fg)]"
                  : "bg-surface-2 text-text hover:bg-surface-3"
              }`}
            >
              {t(`nav.${route.key}`)}
            </Tab>
          );
        })}
      </nav>
      {children}
    </div>
  );
}
