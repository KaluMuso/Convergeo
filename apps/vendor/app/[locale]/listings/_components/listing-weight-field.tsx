"use client";

import { useId } from "react";

import {
  formatWeightGramsLabel,
  listingWeightWarningKind,
  parseListingWeightGramsInput,
} from "../_lib/listing-weight-warning";
import { Input } from "../new/_lib/ui";

type ListingWeightFieldProps = {
  categorySlug: string | null | undefined;
  value: string;
  onChange: (value: string) => void;
  label: string;
  helpText: string;
  warningTooLight: (values: { weight: string }) => string;
  warningTooHeavy: (values: { weight: string }) => string;
  errorMessage?: string;
};

export function ListingWeightField({
  categorySlug,
  value,
  onChange,
  label,
  helpText,
  warningTooLight,
  warningTooHeavy,
  errorMessage,
}: ListingWeightFieldProps) {
  const baseId = useId();
  const fieldId = `${baseId}-weight`;
  const helpId = `${fieldId}-help`;
  const errorId = `${fieldId}-error`;
  const warnId = `${fieldId}-warn`;

  const warnKind = listingWeightWarningKind(categorySlug, value);
  const grams = parseListingWeightGramsInput(value);
  const weightLabel = grams !== null ? formatWeightGramsLabel(grams) : "";
  const warnMessage =
    warnKind === "too_light"
      ? warningTooLight({ weight: weightLabel })
      : warnKind === "too_heavy"
        ? warningTooHeavy({ weight: weightLabel })
        : null;

  const describedBy = [helpId, errorMessage ? errorId : undefined, warnMessage ? warnId : undefined]
    .filter(Boolean)
    .join(" ");

  return (
    <div className="flex w-full min-w-0 flex-col gap-2">
      <label htmlFor={fieldId} className="font-body text-sm font-medium text-text">
        {label}
      </label>
      <Input
        id={fieldId}
        inputMode="numeric"
        value={value}
        data-testid="listing-weight-grams"
        error={Boolean(errorMessage)}
        aria-invalid={errorMessage ? true : undefined}
        aria-describedby={describedBy || undefined}
        onChange={(event) => onChange(event.target.value)}
      />
      {errorMessage ? (
        <p id={errorId} role="alert" className="font-body text-sm text-danger">
          {errorMessage}
        </p>
      ) : null}
      <p id={helpId} className="font-body text-sm text-text-2">
        {helpText}
      </p>
      {warnMessage ? (
        <p
          id={warnId}
          role="status"
          aria-live="polite"
          data-testid="listing-weight-warning"
          className="max-w-full wrap-break-word font-body text-sm text-warning"
        >
          {warnMessage}
        </p>
      ) : null}
    </div>
  );
}
