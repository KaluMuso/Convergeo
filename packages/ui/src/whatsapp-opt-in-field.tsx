"use client";

import type { ReactNode } from "react";

import { Checkbox } from "./checkbox";

export type WhatsappOptInFieldProps = {
  id: string;
  label: ReactNode;
  stopHint: ReactNode;
  checked: boolean;
  disabled?: boolean;
  onChange: (checked: boolean) => void;
};

/**
 * Meta-compliant WhatsApp marketing/updates opt-in: never pre-ticked by callers;
 * STOP hint for checkout and signup surfaces.
 */
export function WhatsappOptInField({
  id,
  label,
  stopHint,
  checked,
  disabled,
  onChange,
}: WhatsappOptInFieldProps) {
  return (
    <div className="space-y-1.5 rounded-lg border border-border bg-surface p-3">
      <Checkbox
        id={id}
        label={label}
        checked={checked}
        disabled={disabled}
        data-testid="whatsapp-opt-in"
        onChange={(event) => onChange(event.target.checked)}
      />
      <p className="ps-8 text-sm text-text-2">{stopHint}</p>
    </div>
  );
}
