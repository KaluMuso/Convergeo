"use client";

import dynamic from "next/dynamic";
import { useTranslations } from "next-intl";
import { useCallback, useState } from "react";

import { Button, Input } from "../../listings/new/_lib/ui";
import { usePartnerADemo } from "../_lib/partner-a-demo-context";
import { canReceiveParcel } from "../_lib/partner-a-demo-model";

const CameraScanner = dynamic(
  () =>
    import("../../scan/_components/camera-scanner").then((m) => ({
      default: m.CameraScanner,
    })),
  { ssr: false, loading: () => null },
);

type Result = "idle" | "ok" | "fail";

export function PartnerReceiveView() {
  const t = useTranslations("vendor.partnerA.receive");
  const { office, parcels, receiveByNumber } = usePartnerADemo();
  const [typed, setTyped] = useState("");
  const [result, setResult] = useState<Result>("idle");
  const [cameraDenied, setCameraDenied] = useState(false);

  const tryReceive = useCallback(
    (raw: string) => {
      const number = raw.trim().toUpperCase();
      const parcel = parcels.find((p) => p.number === number);
      if (!parcel || !canReceiveParcel(parcel, office)) {
        setResult("fail");
        return;
      }
      receiveByNumber(number);
      setResult("ok");
      setTyped(number);
    },
    [office, parcels, receiveByNumber],
  );

  return (
    <section className="space-y-4">
      <header className="space-y-1">
        <h1 className="m-0 font-display text-h2 font-bold text-display-ink">{t("title")}</h1>
        <p className="m-0 text-sm text-text-2">{t("intro")}</p>
      </header>

      <Button
        type="button"
        className="min-h-[3.25rem] w-full text-lg"
        onClick={() => tryReceive(typed)}
        disabled={!typed.trim()}
        loadingLabel=""
        data-testid="partner-receive-submit"
      >
        {t("receiveButton")}
      </Button>

      <label className="block space-y-1 text-sm">
        <span className="text-text-2">{t("typeLabel")}</span>
        <Input
          value={typed}
          onChange={(e) => {
            setTyped(e.target.value);
            setResult("idle");
          }}
          className="min-h-11 font-mono uppercase"
          autoComplete="off"
          inputMode="text"
          placeholder={t("typePlaceholder")}
        />
      </label>

      {!cameraDenied ? (
        <div className="overflow-hidden rounded-xl border border-border">
          <CameraScanner
            disabled={false}
            onCameraDenied={() => setCameraDenied(true)}
            onQrDetected={(token) => tryReceive(token)}
          />
        </div>
      ) : (
        <p className="text-sm text-text-2">{t("cameraDenied")}</p>
      )}

      {result !== "idle" ? (
        <p
          role="status"
          className={`m-0 rounded-lg px-3 py-3 text-center text-base font-semibold ${
            result === "ok"
              ? "bg-emerald-600/15 text-emerald-800 dark:text-emerald-200"
              : "bg-red-600/15 text-red-800 dark:text-red-200"
          }`}
          data-testid="partner-receive-result"
          data-result={result}
        >
          {result === "ok" ? t("resultOk") : t("resultFail")}
        </p>
      ) : null}
    </section>
  );
}
