"use client";

import { glassClass } from "@vergeo/ui/src/glass";
import { useEffect, useRef, useState } from "react";

import {
  computePayWithinParts,
  formatPayWithinLabel,
  type PayWithinLabelTemplates,
} from "./to-pay-utils";

const MINUTE_MS = 60_000;

type ToPayCountdownStripProps = {
  payBy: string;
  headline: string;
  withinLabels: PayWithinLabelTemplates;
  ariaLabelTemplate: (time: string) => string;
  onExpired?: () => void;
};

export function ToPayCountdownStrip({
  payBy,
  headline,
  withinLabels,
  ariaLabelTemplate,
  onExpired,
}: ToPayCountdownStripProps) {
  const [nowMs, setNowMs] = useState<number | null>(null);
  const expiredNotified = useRef(false);

  useEffect(() => {
    expiredNotified.current = false;
    const endsAtMs = new Date(payBy).getTime();
    if (!Number.isFinite(endsAtMs)) {
      setNowMs(Date.now());
      return;
    }

    const syncNow = () => setNowMs(Date.now());

    const notifyIfExpired = () => {
      if (endsAtMs <= Date.now() && !expiredNotified.current) {
        expiredNotified.current = true;
        onExpired?.();
      }
    };

    syncNow();
    notifyIfExpired();

    const minuteTimer = window.setInterval(() => {
      syncNow();
      notifyIfExpired();
    }, MINUTE_MS);

    let expiryTimer: number | undefined;
    const msLeft = endsAtMs - Date.now();
    if (msLeft > 0) {
      expiryTimer = window.setTimeout(() => {
        syncNow();
        notifyIfExpired();
      }, msLeft);
    }

    return () => {
      window.clearInterval(minuteTimer);
      if (expiryTimer !== undefined) {
        window.clearTimeout(expiryTimer);
      }
    };
  }, [payBy, onExpired]);

  const parts = nowMs === null ? computePayWithinParts(payBy) : computePayWithinParts(payBy, nowMs);
  const label = formatPayWithinLabel(parts, withinLabels);
  const expired = parts.kind === "expired";

  return (
    <div
      className={`${glassClass("bar")} flex min-w-0 flex-col gap-2 rounded-card px-3 py-3 sm:flex-row sm:items-center sm:justify-between sm:gap-3`}
      data-testid="to-pay-countdown-strip"
    >
      <p className="min-w-0 text-sm font-medium text-display-ink">{headline}</p>
      {expired ? (
        <p
          role="status"
          className="shrink-0 text-sm font-medium text-danger"
          data-testid="to-pay-expired"
        >
          {withinLabels.expired}
        </p>
      ) : (
        <p
          role="status"
          className="shrink-0 text-sm font-semibold text-display-ink"
          data-testid="to-pay-within"
          aria-label={ariaLabelTemplate(label)}
        >
          {label}
        </p>
      )}
    </div>
  );
}
