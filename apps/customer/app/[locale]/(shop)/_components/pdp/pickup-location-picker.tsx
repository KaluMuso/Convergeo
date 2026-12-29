"use client";

import type { PickupLocation } from "./pickup-locations";

export type PickupLocationPickerLabels = {
  heading: string;
  selectAria: string;
  placeholder: string;
  loading: string;
  loadError: string;
  unavailable: string;
};

export type PickupLocationPickerProps = {
  locations: PickupLocation[];
  loading: boolean;
  loadError: boolean;
  selectedLocationId: string | null;
  onSelect: (locationId: string) => void;
  labels: PickupLocationPickerLabels;
};

/**
 * Branch selection for a branch-tracked listing. A listing with exactly one
 * branch arrives already selected and still shows its name. Rendered only when the listing is known branch-tracked
 * (see use-pickup-location-selection.ts); a legacy pooled listing never
 * shows this at all.
 */
export function PickupLocationPicker({
  locations,
  loading,
  loadError,
  selectedLocationId,
  onSelect,
  labels,
}: PickupLocationPickerProps) {
  if (loading) {
    return (
      <p
        className="text-sm text-text-2"
        data-testid="pdp-pickup-location-loading"
        aria-live="polite"
      >
        {labels.loading}
      </p>
    );
  }

  if (loadError) {
    return (
      <p
        className="rounded border border-danger/30 bg-danger/10 px-2.5 py-1 text-sm font-medium text-danger"
        role="alert"
        data-testid="pdp-pickup-location-load-error"
      >
        {labels.loadError}
      </p>
    );
  }

  if (locations.length === 0) {
    return (
      <p
        className="text-sm text-text-2"
        role="status"
        data-testid="pdp-pickup-location-unavailable"
      >
        {labels.unavailable}
      </p>
    );
  }

  if (locations.length === 1) {
    const only = locations[0]!;
    return (
      <div className="flex flex-col gap-1">
        <span className="text-sm font-medium text-text">{labels.heading}</span>
        <p className="text-sm text-text-2" data-testid="pdp-pickup-location-single" role="status">
          {only.landmark || only.id}
        </p>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      <label className="text-sm font-medium text-text" htmlFor="pdp-pickup-location">
        {labels.heading}
      </label>
      <select
        id="pdp-pickup-location"
        data-testid="pdp-pickup-location-select"
        aria-label={labels.selectAria}
        className="min-h-11 rounded border border-border bg-bg px-3 text-sm"
        value={selectedLocationId ?? ""}
        onChange={(event) => onSelect(event.target.value)}
      >
        <option value="" disabled>
          {labels.placeholder}
        </option>
        {locations.map((location) => (
          <option key={location.id} value={location.id}>
            {location.landmark || location.id}
          </option>
        ))}
      </select>
    </div>
  );
}
