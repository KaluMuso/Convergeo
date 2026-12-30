"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";

import { Button, Input } from "../../listings/new/_lib/ui";
import { usePartnerADemo } from "../_lib/partner-a-demo-context";
import { PARTNER_A_HANDOVER_DEMO_CODE } from "../_lib/partner-a-demo-model";

export function PartnerHandoverView() {
  const t = useTranslations("vendor.partnerA.handover");
  const { handOver } = usePartnerADemo();
  const [number, setNumber] = useState("");
  const [code, setCode] = useState("");
  const [status, setStatus] = useState<"idle" | "ok" | "wrong" | "locked" | "invalid">("idle");

  const submit = () => {
    const outcome = handOver(number, code);
    setStatus(outcome);
  };

  return (
    <section className="space-y-4">
      <header className="space-y-1">
        <h1 className="m-0 font-display text-h2 font-bold text-display-ink">{t("title")}</h1>
        <p className="m-0 text-sm text-text-2">{t("intro")}</p>
      </header>

      <p className="m-0 rounded-lg bg-surface-2 px-3 py-2 text-sm text-text">
        {t("demoCodeHint", { code: PARTNER_A_HANDOVER_DEMO_CODE })}
      </p>

      <label className="block space-y-1 text-sm">
        <span className="text-text-2">{t("numberLabel")}</span>
        <Input
          className="min-h-11 font-mono uppercase"
          value={number}
          onChange={(e) => {
            setNumber(e.target.value);
            setStatus("idle");
          }}
          autoComplete="off"
        />
      </label>

      <label className="block space-y-1 text-sm">
        <span className="text-text-2">{t("codeLabel")}</span>
        <Input
          className="min-h-11 font-mono tracking-widest"
          value={code}
          onChange={(e) => {
            setCode(e.target.value.replace(/\D/g, "").slice(0, 6));
            setStatus("idle");
          }}
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={6}
        />
      </label>

      <Button type="button" className="min-h-11 w-full" loadingLabel="" onClick={submit}>
        {t("confirmButton")}
      </Button>

      {status !== "idle" ? (
        <p
          role="status"
          className={`m-0 rounded-lg px-3 py-3 text-sm font-medium ${
            status === "ok"
              ? "bg-emerald-600/15 text-emerald-800 dark:text-emerald-200"
              : "bg-red-600/15 text-red-800 dark:text-red-200"
          }`}
          data-testid="partner-handover-status"
          data-status={status}
        >
          {t(`status.${status}`)}
        </p>
      ) : null}
    </section>
  );
}
