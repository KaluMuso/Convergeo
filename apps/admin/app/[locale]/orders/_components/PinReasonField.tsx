"use client";

import { useTranslations } from "next-intl";

/** The API refuses a shorter or longer reason. */
const PIN_REASON_MIN = 10;
const PIN_REASON_MAX = 500;

export function isPinReasonReady(reason: string): boolean {
  return reason.trim().length >= PIN_REASON_MIN;
}

type Props = {
  id: string;
  value: string;
  onChange: (value: string) => void;
};

/** Why a full admin finishes a delivery without the buyer's PIN. Kept in the audit log. */
export function PinReasonField({ id, value, onChange }: Props) {
  const t = useTranslations("admin.orders.pinReason");
  return (
    <label className="block space-y-1 text-sm">
      <span className="font-medium text-text">{t("label")}</span>
      <textarea
        className="min-h-20 w-full rounded-md border border-border px-3 py-2"
        value={value}
        maxLength={PIN_REASON_MAX}
        aria-describedby={`${id}-hint`}
        onChange={(change) => onChange(change.target.value)}
        data-testid="pin-reason"
      />
      <span id={`${id}-hint`} className="block text-xs text-muted">
        {t("hint")}
      </span>
    </label>
  );
}
