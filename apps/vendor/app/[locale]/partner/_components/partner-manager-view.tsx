"use client";

import { useTranslations } from "next-intl";

import { usePartnerADemo } from "../_lib/partner-a-demo-context";
import {
  PARTNER_STEP_ORDER,
  partnerManagerTotals,
  sortPartnerParcels,
} from "../_lib/partner-a-demo-model";

import { PartnerParcelCard } from "./partner-parcel-card";

export function PartnerManagerView() {
  const t = useTranslations("vendor.partnerA.manager");
  const { office, parcels } = usePartnerADemo();
  const totals = partnerManagerTotals(parcels);
  const sorted = sortPartnerParcels(parcels);

  return (
    <section className="space-y-4">
      <header className="space-y-1">
        <h1 className="m-0 font-display text-h2 font-bold text-display-ink">{t("title")}</h1>
        <p className="m-0 text-sm text-text-2">{t("intro")}</p>
      </header>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <div className="rounded-xl border border-border bg-surface p-3">
          <p className="m-0 text-xs text-text-2">{t("lateTotal")}</p>
          <p className="m-0 text-2xl font-bold text-display-ink">{totals.late}</p>
        </div>
        <div className="rounded-xl border border-border bg-surface p-3">
          <p className="m-0 text-xs text-text-2">{t("parcelTotal")}</p>
          <p className="m-0 text-2xl font-bold text-display-ink">{parcels.length}</p>
        </div>
      </div>

      <ul className="m-0 list-none space-y-1 p-0 text-sm">
        {PARTNER_STEP_ORDER.map((step) => (
          <li key={step} className="flex justify-between gap-2 border-b border-border py-2">
            <span>{t(`steps.${step}`)}</span>
            <span className="font-mono">{totals.byStep[step]}</span>
          </li>
        ))}
      </ul>

      <div className="space-y-2">
        <h2 className="m-0 text-base font-semibold text-display-ink">{t("allParcels")}</h2>
        <ul className="m-0 flex list-none flex-col gap-3 p-0">
          {sorted.map((parcel) => (
            <PartnerParcelCard key={parcel.id} parcel={parcel} office={office} />
          ))}
        </ul>
      </div>
    </section>
  );
}
