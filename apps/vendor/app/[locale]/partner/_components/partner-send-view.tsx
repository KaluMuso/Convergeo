"use client";

import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { Button } from "../../listings/new/_lib/ui";
import { usePartnerADemo } from "../_lib/partner-a-demo-context";
import {
  PARTNER_OFFICE_LABEL,
  canSendOnTrip,
  type PartnerOfficeId,
} from "../_lib/partner-a-demo-model";

const TRIP_TOWNS: PartnerOfficeId[] = ["coppervale", "mangrove_bay"];

export function PartnerSendView() {
  const t = useTranslations("vendor.partnerA.send");
  const { office, parcels, sendTrip } = usePartnerADemo();
  const [selected, setSelected] = useState<string[]>([]);
  const [town, setTown] = useState<PartnerOfficeId>("coppervale");
  const [message, setMessage] = useState<string | null>(null);

  const candidates = useMemo(
    () => (office === "lusaka_hub" ? parcels.filter((p) => canSendOnTrip(p)) : []),
    [office, parcels],
  );

  if (office !== "lusaka_hub") {
    return (
      <p className="text-sm text-text-2" data-testid="partner-send-hub-only">
        {t("hubOnly")}
      </p>
    );
  }

  const toggle = (id: string) => {
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
    setMessage(null);
  };

  const onSend = () => {
    const { sent, skipped } = sendTrip(selected, town);
    setMessage(t("result", { sent, skipped }));
    setSelected([]);
  };

  return (
    <section className="space-y-4">
      <header className="space-y-1">
        <h1 className="m-0 font-display text-h2 font-bold text-display-ink">{t("title")}</h1>
        <p className="m-0 text-sm text-text-2">{t("intro")}</p>
      </header>

      <label className="flex min-h-11 flex-col gap-1 text-sm sm:flex-row sm:items-center sm:gap-2">
        <span className="text-text-2">{t("townLabel")}</span>
        <select
          className="min-h-11 flex-1 rounded-lg border border-border bg-surface px-3"
          value={town}
          onChange={(e) => setTown(e.target.value as PartnerOfficeId)}
        >
          {TRIP_TOWNS.map((id) => (
            <option key={id} value={id}>
              {PARTNER_OFFICE_LABEL[id]}
            </option>
          ))}
        </select>
      </label>

      <ul className="m-0 list-none space-y-2 p-0">
        {candidates.map((p) => (
          <li key={p.id}>
            <label className="flex min-h-11 cursor-pointer items-center gap-3 rounded-lg border border-border px-3">
              <input
                type="checkbox"
                className="size-5"
                checked={selected.includes(p.id)}
                onChange={() => toggle(p.id)}
              />
              <span className="font-mono text-sm">{p.number}</span>
              <span className="text-sm text-text-2">
                {PARTNER_OFFICE_LABEL[p.destinationOffice]}
              </span>
            </label>
          </li>
        ))}
      </ul>

      {candidates.length === 0 ? <p className="text-sm text-text-2">{t("empty")}</p> : null}

      <Button
        type="button"
        className="min-h-11 w-full"
        disabled={selected.length === 0}
        onClick={onSend}
        loadingLabel=""
        data-testid="partner-send-trip"
      >
        {t("sendButton")}
      </Button>

      {message ? (
        <p role="status" className="m-0 text-sm text-text">
          {message}
        </p>
      ) : null}
    </section>
  );
}
