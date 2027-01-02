"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";

import { useVendorNavCapabilities } from "../../_components/vendor-nav-capabilities-context";

import type { VendorNavItemKey } from "../../_components/vendor-nav-config";
import type { BusinessType } from "../../_lib/business-type";
import type { HomeTask } from "../../_lib/home-tasks";

type Step = {
  key: "one" | "two" | "three";
  /** Path after the locale. */
  href: string;
  /** Nav capability the screen depends on; the step is dropped while it is off. */
  needs: VendorNavItemKey;
};

export const FIRST_WEEK_STEPS: Record<BusinessType, readonly Step[]> = {
  shop: [
    { key: "one", href: "/listings/new", needs: "listings" },
    { key: "two", href: "/payouts", needs: "payouts" },
    { key: "three", href: "/profile", needs: "profile" },
  ],
  wholesaler: [
    { key: "one", href: "/listings", needs: "listings" },
    { key: "two", href: "/offers", needs: "offers" },
    { key: "three", href: "/source", needs: "source" },
  ],
  service_provider: [
    { key: "one", href: "/services/new", needs: "services" },
    { key: "two", href: "/profile", needs: "profile" },
    { key: "three", href: "/rfq", needs: "rfq" },
  ],
  event_organiser: [
    { key: "one", href: "/events/new", needs: "events" },
    { key: "two", href: "/scan", needs: "scan" },
    { key: "three", href: "/events", needs: "events" },
  ],
  transporter: [
    { key: "one", href: "/jobs", needs: "jobs" },
    { key: "two", href: "/payouts", needs: "payouts" },
  ],
  institution: [
    { key: "one", href: "/profile", needs: "profile" },
    { key: "two", href: "/listings/new", needs: "listings" },
    { key: "three", href: "/settings", needs: "settings" },
  ],
};

export function FirstWeekChecklist({
  locale,
  type,
  today = [],
  hideProfile,
}: {
  locale: string;
  type: BusinessType;
  today?: readonly HomeTask[];
  hideProfile?: boolean;
}) {
  const t = useTranslations("vendor.home.firstWeek");
  const capabilities = useVendorNavCapabilities();
  const steps = FIRST_WEEK_STEPS[type].filter(
    (step) =>
      capabilities[step.needs] &&
      !(hideProfile && step.needs === "profile") &&
      !today.some(
        (task) =>
          (task.href === step.href && (step.href.endsWith("/new") || step.href === "/profile")) ||
          (task.key === "payoutMethod" && step.needs === "payouts"),
      ),
  );

  if (steps.length === 0) {
    return null;
  }

  return (
    <section
      className="rounded-2xl border border-dashed border-border bg-bg-2 p-4"
      aria-labelledby="vendor-first-week-heading"
      data-testid={`vendor-first-week-${type}`}
    >
      <h2 id="vendor-first-week-heading" className="text-base font-semibold text-text">
        {t("heading")}
      </h2>
      <p className="mt-1 text-sm text-text-2">{t(`${type}.intro`)}</p>
      <ol className="mt-2 flex list-decimal flex-col pl-5 text-sm text-text">
        {steps.map((step) => (
          <li key={step.key}>
            <Link
              className="inline-flex min-h-11 items-center font-medium text-primary underline focus-visible:outline-none focus-visible:shadow-focusRing"
              href={`/${locale}${step.href}`}
            >
              {t(`${type}.${step.key}`)}
            </Link>
          </li>
        ))}
      </ol>
    </section>
  );
}
