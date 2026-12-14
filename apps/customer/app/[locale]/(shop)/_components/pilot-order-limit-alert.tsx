"use client";

import { formatK } from "@vergeo/i18n";
import { useId, useMemo } from "react";

import { exceedsPilotOrderCap, fillPilotOrderLimitTemplate } from "@/lib/pilot-order-cap";

type PilotOrderLimitAlertProps = {
  id: string;
  message: string;
  politeness?: "assertive" | "polite";
};

export function pilotOrderLimitBlocked(
  totalNgwee: number,
  capNgwee: number | null | undefined,
): boolean {
  return exceedsPilotOrderCap(totalNgwee, capNgwee);
}

export function usePilotOrderLimitUi({
  locale,
  totalNgwee,
  capNgwee,
  messageTemplate,
}: {
  locale: string;
  totalNgwee: number;
  capNgwee: number | null | undefined;
  messageTemplate: string;
}): { blocked: boolean; alertId: string | undefined; message: string | null } {
  const alertId = useId();
  return useMemo(() => {
    if (!pilotOrderLimitBlocked(totalNgwee, capNgwee) || capNgwee == null) {
      return { blocked: false, alertId: undefined, message: null };
    }
    return {
      blocked: true,
      alertId,
      message: fillPilotOrderLimitTemplate(
        messageTemplate,
        formatK(capNgwee, { locale: `${locale}-ZM` }),
      ),
    };
  }, [alertId, capNgwee, locale, messageTemplate, totalNgwee]);
}

export function PilotOrderLimitAlert({
  id,
  message,
  politeness = "polite",
}: PilotOrderLimitAlertProps) {
  return (
    <p
      id={id}
      role="alert"
      aria-live={politeness}
      className="rounded border border-warning/40 bg-warning/10 p-3 text-sm text-text"
      data-testid="pilot-order-limit-alert"
    >
      {message}
    </p>
  );
}
