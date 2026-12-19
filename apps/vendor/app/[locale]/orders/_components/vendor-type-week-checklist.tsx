"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";

import type { VendorBusinessType } from "../../../../lib/vendor-business-type";

const CHECKLIST_ITEM_KEYS = ["one", "two", "three"] as const;

type VendorTypeWeekChecklistProps = {
  locale: string;
  type: VendorBusinessType;
};

export function VendorTypeWeekChecklist({ locale, type }: VendorTypeWeekChecklistProps) {
  const t = useTranslations("vendor.typeWeekChecklist");

  return (
    <section
      className="rounded-2xl border border-dashed border-border bg-bg-2 p-4"
      data-testid={`vendor-type-week-checklist-${type}`}
    >
      <h2 className="text-base font-semibold text-text">{t("heading")}</h2>
      <p className="mt-1 text-sm text-text-2">{t(`${type}.intro`)}</p>
      <ol className="mt-3 flex list-decimal flex-col gap-2 pl-5 text-sm text-text">
        {CHECKLIST_ITEM_KEYS.map((key) => {
          const href = t(`${type}.items.${key}.href`, { default: "" });
          const label = t(`${type}.items.${key}.label`);
          if (href) {
            return (
              <li key={key}>
                <Link className="font-medium text-primary underline" href={`/${locale}${href}`}>
                  {label}
                </Link>
              </li>
            );
          }
          return <li key={key}>{label}</li>;
        })}
      </ol>
    </section>
  );
}
