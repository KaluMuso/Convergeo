"use client";

import { Button } from "@vergeo/ui/src/button";
import { Input } from "@vergeo/ui/src/input";
import { Select } from "@vergeo/ui/src/select";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useState, useTransition } from "react";

import { encodeSearchFilters, type SearchFilterState } from "./search-filters";

export type SearchCategoryOption = {
  path: string;
  label: string;
};

export type SearchFilterPanelLabels = {
  heading: string;
  price: string;
  minPrice: string;
  maxPrice: string;
  category: string;
  categoryAll: string;
  apply: string;
  clear: string;
  facetCount: string;
  priceRangeInvalid?: string;
};

type SearchFilterPanelProps = {
  labels: SearchFilterPanelLabels;
  categories: SearchCategoryOption[];
  initialState: SearchFilterState;
  categoryCounts?: Record<string, number>;
  className?: string;
  onApplied?: () => void;
  /** Hide price inputs for non-commerce tabs (services/events). */
  showPriceFilters?: boolean;
  /** Prefix for field ids. Give each copy on a page its own prefix. */
  idPrefix?: string;
};

function mergeSearchParams(current: URLSearchParams, filters: SearchFilterState): URLSearchParams {
  const next = new URLSearchParams(current.toString());
  next.delete("page");
  next.delete("min_price");
  next.delete("max_price");
  next.delete("category_path");

  const encoded = encodeSearchFilters(filters);
  for (const [key, value] of encoded.entries()) {
    next.set(key, value);
  }

  return next;
}

export function SearchFilterPanel({
  labels,
  categories,
  initialState,
  categoryCounts = {},
  className,
  onApplied,
  showPriceFilters = true,
  idPrefix = "search-filters",
}: SearchFilterPanelProps) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [isPending, startTransition] = useTransition();
  const [state, setState] = useState<SearchFilterState>(initialState);
  const [priceError, setPriceError] = useState<string | null>(null);
  // Fixed, not useId(): this panel loads in a lazy boundary and a generated id differs
  // between the server HTML and the client, which logs a hydration warning in development.
  const priceGroupId = `${idPrefix}-price`;
  const minPriceId = `${priceGroupId}-min`;
  const maxPriceId = `${priceGroupId}-max`;
  const priceErrorId = `${priceGroupId}-error`;

  const pushFilters = useCallback(
    (next: SearchFilterState) => {
      const params = mergeSearchParams(searchParams, next);
      const query = params.toString();
      startTransition(() => {
        router.push(query ? `${pathname}?${query}` : pathname, {
          scroll: false,
        });
        onApplied?.();
      });
    },
    [onApplied, pathname, router, searchParams, startTransition],
  );

  return (
    <aside
      className={[
        "flex flex-col gap-4 rounded-[var(--r-lg)] border border-[var(--border)] bg-[var(--surface)] p-4 lg:sticky lg:top-20 lg:self-start",
        className,
      ]
        .filter(Boolean)
        .join(" ")}
      aria-label={labels.heading}
      data-testid="search-filter-panel"
    >
      <h2 className="text-[var(--fs-h3)] font-semibold text-[var(--text)]">{labels.heading}</h2>

      {showPriceFilters ? (
        <fieldset
          className="flex flex-col gap-2 border-0 p-0"
          aria-describedby={priceError ? priceErrorId : undefined}
        >
          <legend className="mb-1 text-sm font-medium text-[var(--text)]">{labels.price}</legend>
          <div className="grid grid-cols-2 gap-2">
            <div className="flex flex-col gap-1">
              <label htmlFor={minPriceId} className="text-sm font-medium text-[var(--text)]">
                {labels.minPrice}
              </label>
              <Input
                id={minPriceId}
                type="number"
                inputMode="numeric"
                min={0}
                placeholder={labels.minPrice}
                value={state.minPrice ?? ""}
                error={Boolean(priceError)}
                aria-invalid={priceError ? true : undefined}
                aria-describedby={priceError ? priceErrorId : undefined}
                onChange={(event) => {
                  setPriceError(null);
                  setState((current) => ({
                    ...current,
                    minPrice: event.target.value || undefined,
                  }));
                }}
              />
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor={maxPriceId} className="text-sm font-medium text-[var(--text)]">
                {labels.maxPrice}
              </label>
              <Input
                id={maxPriceId}
                type="number"
                inputMode="numeric"
                min={0}
                placeholder={labels.maxPrice}
                value={state.maxPrice ?? ""}
                error={Boolean(priceError)}
                aria-invalid={priceError ? true : undefined}
                aria-describedby={priceError ? priceErrorId : undefined}
                onChange={(event) => {
                  setPriceError(null);
                  setState((current) => ({
                    ...current,
                    maxPrice: event.target.value || undefined,
                  }));
                }}
              />
            </div>
          </div>
          {priceError ? (
            <p id={priceErrorId} role="alert" className="text-sm text-danger">
              {priceError}
            </p>
          ) : null}
        </fieldset>
      ) : null}

      <fieldset className="flex flex-col gap-2 border-0 p-0">
        <legend className="mb-1 text-sm font-medium text-[var(--text)]">{labels.category}</legend>
        <Select
          value={state.categoryPath ?? ""}
          onChange={(event) =>
            setState((current) => ({
              ...current,
              categoryPath: event.target.value || undefined,
            }))
          }
          aria-label={labels.category}
        >
          <option value="">{labels.categoryAll}</option>
          {categories.map((category) => {
            const count = categoryCounts[category.path];
            const label =
              count !== undefined && count > 0
                ? labels.facetCount
                    .replace("{label}", category.label)
                    .replace("{count}", String(count))
                : category.label;
            return (
              <option key={category.path} value={category.path}>
                {label}
              </option>
            );
          })}
        </Select>
      </fieldset>

      <div className="flex flex-col gap-2">
        <Button
          type="button"
          disabled={isPending}
          loading={isPending}
          loadingLabel={labels.apply}
          onClick={() => {
            if (
              state.minPrice &&
              state.maxPrice &&
              Number(state.minPrice) > Number(state.maxPrice)
            ) {
              setPriceError(labels.priceRangeInvalid ?? labels.price);
              return;
            }
            setPriceError(null);
            pushFilters(state);
          }}
        >
          {labels.apply}
        </Button>
        <Button
          type="button"
          variant="secondary"
          disabled={isPending}
          loading={isPending}
          loadingLabel={labels.clear}
          onClick={() => {
            const cleared: SearchFilterState = {};
            setState(cleared);
            pushFilters(cleared);
          }}
        >
          {labels.clear}
        </Button>
      </div>
    </aside>
  );
}
