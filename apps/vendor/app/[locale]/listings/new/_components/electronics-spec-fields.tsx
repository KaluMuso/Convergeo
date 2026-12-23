"use client";

import { useId } from "react";

import type { ElectronicsSpecFormValues } from "@vergeo/config";

export type ElectronicsSpecLabels = {
  heading: string;
  help: string;
  warranty: string;
  warrantyPlaceholder: string;
  wattage: string;
  wattagePlaceholder: string;
  capacity: string;
  capacityPlaceholder: string;
  model: string;
  modelPlaceholder: string;
  installationAvailable: string;
  installationUnset: string;
  installationYes: string;
  installationNo: string;
  extraDetailsHeading: string;
};

export function ElectronicsSpecFields({
  values,
  onChange,
  labels,
}: {
  values: ElectronicsSpecFormValues;
  onChange: (next: ElectronicsSpecFormValues) => void;
  labels: ElectronicsSpecLabels;
}) {
  const id = useId();
  return (
    <fieldset className="flex min-w-0 flex-col gap-3">
      <legend className="font-medium">{labels.heading}</legend>
      <p id={`${id}-help`} className="text-sm text-text-2">
        {labels.help}
      </p>
      <div className="grid min-w-0 gap-3 sm:grid-cols-2">
        <label className="flex min-w-0 flex-col gap-1">
          {labels.warranty}
          <input
            value={values.warranty}
            maxLength={120}
            placeholder={labels.warrantyPlaceholder}
            aria-describedby={`${id}-help`}
            onChange={(event) => onChange({ ...values, warranty: event.target.value })}
            className="min-w-0 rounded border border-border p-2"
          />
        </label>
        <label className="flex min-w-0 flex-col gap-1">
          {labels.model}
          <input
            value={values.model}
            maxLength={120}
            placeholder={labels.modelPlaceholder}
            onChange={(event) => onChange({ ...values, model: event.target.value })}
            className="min-w-0 rounded border border-border p-2"
          />
        </label>
        <label className="flex min-w-0 flex-col gap-1">
          {labels.wattage}
          <input
            value={values.wattage}
            maxLength={40}
            placeholder={labels.wattagePlaceholder}
            onChange={(event) => onChange({ ...values, wattage: event.target.value })}
            className="min-w-0 rounded border border-border p-2"
          />
        </label>
        <label className="flex min-w-0 flex-col gap-1">
          {labels.capacity}
          <input
            value={values.capacity}
            maxLength={40}
            placeholder={labels.capacityPlaceholder}
            onChange={(event) => onChange({ ...values, capacity: event.target.value })}
            className="min-w-0 rounded border border-border p-2"
          />
        </label>
      </div>
      <label className="flex min-w-0 flex-col gap-1 sm:max-w-sm">
        {labels.installationAvailable}
        <select
          value={values.installationAvailable}
          onChange={(event) =>
            onChange({
              ...values,
              installationAvailable: event.target
                .value as ElectronicsSpecFormValues["installationAvailable"],
            })
          }
          className="min-h-11 rounded border border-border p-2"
        >
          <option value="">{labels.installationUnset}</option>
          <option value="yes">{labels.installationYes}</option>
          <option value="no">{labels.installationNo}</option>
        </select>
      </label>
    </fieldset>
  );
}
