"use client";

import { LinkButton } from "@vergeo/ui/src/link-button";
import { useTranslations } from "next-intl";

export type CustomerDetails = {
  phone: string | null;
  address: {
    landmark: string;
    area: string | null;
    lat: number | null;
    lng: number | null;
  } | null;
};

/** How to reach the customer of a paid job, and where to go. */
export function CustomerContact({ customer }: { customer: CustomerDetails }) {
  const t = useTranslations("vendor.jobs.booked.customer");
  const { phone, address } = customer;
  const pin = address && address.lat !== null && address.lng !== null ? address : null;

  return (
    <section
      className="space-y-3 rounded border border-border bg-surface p-4"
      aria-labelledby="job-customer-title"
      data-testid="job-customer"
    >
      <h2 id="job-customer-title" className="text-base font-semibold text-display-ink">
        {t("title")}
      </h2>
      {address ? (
        <p className="break-words text-sm text-text">
          {[address.landmark, address.area].filter(Boolean).join(", ")}
        </p>
      ) : (
        <p className="text-sm text-text-2">{t("noAddress")}</p>
      )}
      <div className="flex flex-col gap-2 sm:flex-row">
        {phone ? (
          <LinkButton href={`tel:${phone}`} variant="secondary" className="min-h-12">
            {t("call", { phone })}
          </LinkButton>
        ) : (
          <p className="text-sm text-text-2">{t("noPhone")}</p>
        )}
        {pin ? (
          <LinkButton
            href={`https://www.google.com/maps/dir/?api=1&destination=${pin.lat},${pin.lng}`}
            target="_blank"
            rel="noopener noreferrer"
            variant="secondary"
            className="min-h-12"
          >
            {t("map")}
          </LinkButton>
        ) : null}
      </div>
      <p className="text-xs text-text-3">{t("privacy")}</p>
    </section>
  );
}
