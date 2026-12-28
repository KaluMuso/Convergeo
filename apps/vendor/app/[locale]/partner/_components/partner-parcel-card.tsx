"use client";

import { StatusChip } from "@vergeo/ui/src/status-chip";
import { useTranslations } from "next-intl";

import {
  PARTNER_OFFICE_LABEL,
  partnerNextStepKey,
  partnerParcelListMode,
  isPartnerParcelLate,
  type PartnerDemoParcel,
  type PartnerOfficeId,
} from "../_lib/partner-a-demo-model";

export function PartnerParcelCard({
  parcel,
  office,
}: {
  parcel: PartnerDemoParcel;
  office: PartnerOfficeId;
}) {
  const t = useTranslations("vendor.partnerA");
  const mode = partnerParcelListMode(parcel, office);
  const late = isPartnerParcelLate(parcel);

  return (
    <li
      className="list-none rounded-xl border border-border bg-surface p-4 shadow-sm"
      data-testid={`partner-parcel-${parcel.number}`}
      data-list-mode={mode}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="m-0 font-mono text-base font-semibold text-display-ink">{parcel.number}</p>
          <p className="m-0 text-sm text-text-2">
            {t("sizeLabel", { size: parcel.size })}
            {mode === "full" ? (
              <>
                {" · "}
                {t("townLabel", { town: PARTNER_OFFICE_LABEL[parcel.destinationOffice] })}
              </>
            ) : (
              <>
                {" · "}
                {t("townLabel", { town: PARTNER_OFFICE_LABEL[parcel.destinationOffice] })}
              </>
            )}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {late ? <StatusChip tone="danger" label={t("lateBadge")} /> : null}
          {parcel.problem ? (
            <StatusChip tone="warning" label={t(`problems.${parcel.problem}`)} />
          ) : null}
        </div>
      </div>
      {mode === "full" ? (
        <p className="m-0 mt-2 text-sm text-text">
          {t("stepLabel")}: {t(`steps.${partnerNextStepKey(parcel)}`)}
        </p>
      ) : (
        <p className="m-0 mt-2 text-sm text-text-2">{t("inboundHint")}</p>
      )}
    </li>
  );
}
