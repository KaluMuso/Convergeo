"use client";

import { useState } from "react";

import { FormField } from "./form-field";
import { Input } from "./input";

/** Row shape from `GET /vendor/listings` (vendor-scoped; own listings only). */
export type VendorCouponListingRow = {
  id: string;
  title: string;
  status: string;
};

export type VendorCouponListingPickerLabels = {
  label: string;
  helpText: string;
  searchPlaceholder: string;
  noMatch: string;
  change: string;
  /** `{title}` */
  selectedTemplate: string;
  loading: string;
  unavailable: string;
};

const MAX_RESULTS = 12;

function normalise(text: string): string {
  return text
    .toLowerCase()
    .normalize("NFD")
    .replace(/[̀-ͯ'’]/g, "")
    .replace(/[^a-z0-9 ]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/** Listings eligible for coupon scope (active shop inventory, not removed). */
export function eligibleVendorCouponListings(
  listings: VendorCouponListingRow[],
): VendorCouponListingRow[] {
  return listings.filter((row) => row.status !== "removed");
}

/** Title search for the coupon listing picker; empty query shows the first N rows. */
export function filterVendorCouponListings(
  listings: VendorCouponListingRow[],
  query: string,
): VendorCouponListingRow[] {
  const eligible = eligibleVendorCouponListings(listings);
  const words = normalise(query).split(" ").filter(Boolean);
  if (!words.length) return eligible.slice(0, MAX_RESULTS);
  const scored: Array<{ row: VendorCouponListingRow; rank: number }> = [];
  for (const row of eligible) {
    const term = normalise(row.title);
    if (!words.every((word) => term.includes(word))) continue;
    const rank = term.startsWith(words.join(" ")) ? 0 : 1;
    scored.push({ row, rank });
  }
  return scored
    .sort(
      (a, b) =>
        a.rank - b.rank ||
        a.row.title.localeCompare(b.row.title, undefined, { sensitivity: "base" }),
    )
    .slice(0, MAX_RESULTS)
    .map((item) => item.row);
}

type Props = {
  value: string;
  onChange: (listingId: string) => void;
  labels: VendorCouponListingPickerLabels;
  listings: VendorCouponListingRow[] | null;
  loading: boolean;
  listId: string;
};

export function VendorCouponListingPicker({
  value,
  onChange,
  labels,
  listings,
  loading,
  listId,
}: Props) {
  const [query, setQuery] = useState("");
  const rows = listings ?? [];
  const matches = filterVendorCouponListings(rows, query);
  const selected = value ? (rows.find((row) => row.id === value) ?? null) : null;

  if (loading && listings === null) {
    return (
      <FormField label={labels.label} helpText={labels.helpText} asGroup>
        <p className="font-body text-sm text-text-2">{labels.loading}</p>
      </FormField>
    );
  }

  if (!loading && listings !== null && eligibleVendorCouponListings(rows).length === 0) {
    return (
      <FormField label={labels.label} helpText={labels.helpText} asGroup required>
        <div className="space-y-2">
          <p className="font-body text-sm text-text-2">{labels.unavailable}</p>
          <input type="hidden" value="" required aria-hidden tabIndex={-1} />
        </div>
      </FormField>
    );
  }

  return (
    <FormField label={labels.label} helpText={labels.helpText} asGroup required>
      <div className="space-y-2">
        <input
          type="hidden"
          value={value}
          required
          readOnly
          aria-hidden
          tabIndex={-1}
          data-testid="coupon-listing-id"
        />
        {selected ? (
          <div className="flex items-center justify-between gap-3 rounded-lg border border-border bg-bg-2 px-3 py-2">
            <p className="min-w-0 font-body text-sm text-text" aria-live="polite">
              {labels.selectedTemplate.replace("{title}", selected.title)}
            </p>
            <button
              type="button"
              className="min-h-11 shrink-0 font-body text-sm text-primary underline"
              onClick={() => {
                onChange("");
                setQuery("");
              }}
            >
              {labels.change}
            </button>
          </div>
        ) : (
          <div data-testid="coupon-listing-picker">
            <Input
              value={query}
              placeholder={labels.searchPlaceholder}
              aria-controls={listId}
              aria-required
              autoComplete="off"
              onChange={(event) => setQuery(event.target.value)}
            />
            <ul id={listId} className="mt-2 flex flex-col gap-1" aria-label={labels.label}>
              {matches.map((row) => (
                <li key={row.id}>
                  <button
                    type="button"
                    className="flex min-h-11 w-full items-center rounded-md border border-border bg-surface px-3 text-left font-body text-sm text-text hover:border-primary"
                    onClick={() => onChange(row.id)}
                  >
                    <span className="truncate">{row.title}</span>
                  </button>
                </li>
              ))}
            </ul>
            {query.trim() && matches.length === 0 ? (
              <p className="mt-1 font-body text-xs text-text-3">{labels.noMatch}</p>
            ) : null}
          </div>
        )}
      </div>
    </FormField>
  );
}
