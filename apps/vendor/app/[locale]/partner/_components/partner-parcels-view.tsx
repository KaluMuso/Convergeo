"use client";

import { useTranslations } from "next-intl";

import { usePartnerADemo } from "../_lib/partner-a-demo-context";
import { parcelRelevantAtOffice, sortPartnerParcels } from "../_lib/partner-a-demo-model";

import { PartnerParcelCard } from "./partner-parcel-card";

export function PartnerParcelsView() {
  const t = useTranslations("vendor.partnerA.parcels");
  const { office, parcels } = usePartnerADemo();
  const visible = sortPartnerParcels(parcels.filter((p) => parcelRelevantAtOffice(p, office)));

  return (
    <section className="space-y-3">
      <header className="space-y-1">
        <h1 className="m-0 font-display text-h2 font-bold text-display-ink">{t("title")}</h1>
        <p className="m-0 text-sm text-text-2">{t("intro")}</p>
      </header>
      {visible.length === 0 ? (
        <p className="text-sm text-text-2">{t("empty")}</p>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-3 p-0">
          {visible.map((parcel) => (
            <PartnerParcelCard key={parcel.id} parcel={parcel} office={office} />
          ))}
        </ul>
      )}
    </section>
  );
}
