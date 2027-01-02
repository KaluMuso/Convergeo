"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";

import { Button, Input } from "../../listings/new/_lib/ui";
import { usePartnerADemo } from "../_lib/partner-a-demo-context";

import type { PartnerProblemKind } from "../_lib/partner-a-demo-model";

const KINDS: PartnerProblemKind[] = ["damaged", "missing", "wrong_office", "refused"];

export function PartnerReportView() {
  const t = useTranslations("vendor.partnerA.report");
  const { reportProblem } = usePartnerADemo();
  const [number, setNumber] = useState("");
  const [kind, setKind] = useState<PartnerProblemKind>("damaged");
  const [result, setResult] = useState<"saved" | "notFound" | null>(null);

  const submit = () => {
    setResult(reportProblem(number, kind) ? "saved" : "notFound");
  };

  return (
    <section className="space-y-4">
      <header className="space-y-1">
        <h1 className="m-0 font-display text-h2 font-bold text-display-ink">{t("title")}</h1>
        <p className="m-0 text-sm text-text-2">{t("intro")}</p>
      </header>

      <label className="block space-y-1 text-sm">
        <span className="text-text-2">{t("numberLabel")}</span>
        <Input
          className="min-h-11 font-mono uppercase"
          value={number}
          onChange={(e) => {
            setNumber(e.target.value);
            setResult(null);
          }}
        />
      </label>

      <fieldset className="m-0 space-y-2 border-0 p-0">
        <legend className="text-sm text-text-2">{t("kindLegend")}</legend>
        {KINDS.map((value) => (
          <label
            key={value}
            className="flex min-h-11 cursor-pointer items-center gap-3 rounded-lg border border-border px-3"
          >
            <input
              type="radio"
              name="partner-problem"
              value={value}
              checked={kind === value}
              onChange={() => {
                setKind(value);
                setResult(null);
              }}
            />
            <span>{t(`kinds.${value}`)}</span>
          </label>
        ))}
      </fieldset>

      <Button
        type="button"
        className="min-h-11 w-full"
        disabled={!number.trim()}
        loadingLabel=""
        onClick={submit}
      >
        {t("submitButton")}
      </Button>

      {result ? (
        <p role={result === "saved" ? "status" : "alert"} className="m-0 text-sm text-text">
          {t(result)}
        </p>
      ) : null}
    </section>
  );
}
