"use client";

import { Button } from "@vergeo/ui/src/button";
import { Checkbox } from "@vergeo/ui/src/checkbox";
import { chromeClass } from "@vergeo/ui/src/chrome";
import { Input } from "@vergeo/ui/src/input";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useMemo, useState, useTransition } from "react";

import { encodePlpFilters, type PlpFilterState } from "./plp-filters";

export type { PlpFilterState } from "./plp-filters";
export { decodePlpFilters, encodePlpFilters } from "./plp-filters";

export type FacetCounts = {
  condition: { value: string; count: number }[];
  availability: { value: string; count: number }[];
  rating: { value: string; count: number }[];
  installation_available?: { value: string; count: number }[];
  brand?: { value: string; count: number }[];
};

export type FacetPanelLabels = {
  heading: string;
  price: string;
  minPrice: string;
  maxPrice: string;
  condition: string;
  conditionNew: string;
  conditionRefurbished: string;
  conditionUsed: string;
  availability: string;
  inStock: string;
  outOfStock: string;
  rating: string;
  rating4Plus: string;
  rating3Plus: string;
  location: string;
  radiusKm: string;
  apply: string;
  clear: string;
  priceRangeInvalid?: string;
  installationAvailable?: string;
  installationYes?: string;
  installationNo?: string;
  brand?: string;
};

type FacetPanelProps = {
  labels: FacetPanelLabels;
  facets: FacetCounts;
  initialState: PlpFilterState;
  showElectronicsFacets?: boolean;
  className?: string;
  /** Called after a successful Apply / Clear navigation (e.g. close mobile drawer). */
  onApplied?: () => void;
  /** Prefix for the price field ids; the mobile drawer passes its own so ids stay unique. */
  idPrefix?: string;
};

function facetCount(buckets: { value: string; count: number }[], value: string): number {
  return buckets.find((bucket) => bucket.value === value)?.count ?? 0;
}

export function FacetPanel({
  labels,
  facets,
  initialState,
  showElectronicsFacets = false,
  className,
  onApplied,
  idPrefix = "plp-facets",
}: FacetPanelProps) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [isPending, startTransition] = useTransition();
  const [state, setState] = useState<PlpFilterState>(initialState);
  const [priceError, setPriceError] = useState<string | null>(null);
  // Fixed, not useId(): this panel loads in a lazy boundary and a generated id
  // differs between the server HTML and the client, which logs a hydration warning in development.
  const priceGroupId = `${idPrefix}-price`;
  const minPriceId = `${priceGroupId}-min`;
  const maxPriceId = `${priceGroupId}-max`;
  const priceErrorId = `${priceGroupId}-error`;

  const sortParam = searchParams.get("sort");

  const pushFilters = useCallback(
    (next: PlpFilterState) => {
      // Drop cursor so filter changes always restart progressive loading from page 1.
      const params = encodePlpFilters(next);
      if (sortParam) {
        params.set("sort", sortParam);
      }
      const query = params.toString();
      startTransition(() => {
        router.push(query ? `${pathname}?${query}` : pathname, {
          scroll: false,
        });
        onApplied?.();
      });
    },
    [onApplied, pathname, router, sortParam, startTransition],
  );

  const applyPriceValidated = useCallback(
    (next: PlpFilterState) => {
      if (next.minPrice && next.maxPrice && Number(next.minPrice) > Number(next.maxPrice)) {
        setPriceError(labels.priceRangeInvalid ?? labels.price);
        return;
      }
      setPriceError(null);
      pushFilters(next);
    },
    [labels.price, labels.priceRangeInvalid, pushFilters],
  );

  const toggleListValue = useCallback(
    (key: "condition" | "availability" | "installationAvailable" | "brand", value: string) => {
      setState((current) => {
        const selected = new Set(current[key] ?? []);
        if (selected.has(value)) {
          selected.delete(value);
        } else {
          selected.add(value);
        }
        return { ...current, [key]: [...selected] };
      });
    },
    [],
  );

  const radiusLabel = useMemo(() => {
    const km = state.radiusKm ?? "10";
    return labels.radiusKm.replace("{km}", km);
  }, [labels.radiusKm, state.radiusKm]);

  return (
    <aside
      className={[
        chromeClass("sheet"),
        "flex flex-col gap-4 rounded-[var(--r-lg)] border border-[var(--border)] p-4 lg:sticky lg:top-20 lg:self-start",
        className,
      ]
        .filter(Boolean)
        .join(" ")}
      aria-label={labels.heading}
      data-testid="plp-facet-panel"
    >
      <h2 className="text-[var(--fs-h3)] font-semibold text-[var(--text)]">{labels.heading}</h2>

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

      <fieldset className="flex flex-col gap-2 border-0 p-0">
        <legend className="mb-1 text-sm font-medium text-[var(--text)]">{labels.condition}</legend>
        <Checkbox
          checked={state.condition.includes("new")}
          onChange={() => toggleListValue("condition", "new")}
          label={`${labels.conditionNew} (${facetCount(facets.condition, "new")})`}
        />
        <Checkbox
          checked={state.condition.includes("refurbished")}
          onChange={() => toggleListValue("condition", "refurbished")}
          label={`${labels.conditionRefurbished} (${facetCount(facets.condition, "refurbished")})`}
        />
        <Checkbox
          checked={state.condition.includes("used")}
          onChange={() => toggleListValue("condition", "used")}
          label={`${labels.conditionUsed} (${facetCount(facets.condition, "used")})`}
        />
      </fieldset>

      <fieldset className="flex flex-col gap-2 border-0 p-0">
        <legend className="mb-1 text-sm font-medium text-[var(--text)]">
          {labels.availability}
        </legend>
        <Checkbox
          checked={state.availability.includes("in_stock")}
          onChange={() => toggleListValue("availability", "in_stock")}
          label={`${labels.inStock} (${facetCount(facets.availability, "in_stock")})`}
        />
        <Checkbox
          checked={state.availability.includes("out_of_stock")}
          onChange={() => toggleListValue("availability", "out_of_stock")}
          label={`${labels.outOfStock} (${facetCount(facets.availability, "out_of_stock")})`}
        />
      </fieldset>

      <fieldset className="flex flex-col gap-2 border-0 p-0">
        <legend className="mb-1 text-sm font-medium text-[var(--text)]">{labels.rating}</legend>
        <Checkbox
          checked={state.minRating === "4"}
          onChange={() =>
            setState((current) => ({
              ...current,
              minRating: current.minRating === "4" ? undefined : "4",
            }))
          }
          label={`${labels.rating4Plus} (${facetCount(facets.rating, "4_plus")})`}
        />
        <Checkbox
          checked={state.minRating === "3"}
          onChange={() =>
            setState((current) => ({
              ...current,
              minRating: current.minRating === "3" ? undefined : "3",
            }))
          }
          label={`${labels.rating3Plus} (${facetCount(facets.rating, "3_plus")})`}
        />
      </fieldset>

      {showElectronicsFacets && labels.installationAvailable ? (
        <fieldset className="flex flex-col gap-2 border-0 p-0">
          <legend className="mb-1 text-sm font-medium text-[var(--text)]">
            {labels.installationAvailable}
          </legend>
          <Checkbox
            checked={(state.installationAvailable ?? []).includes("yes")}
            onChange={() => toggleListValue("installationAvailable", "yes")}
            label={`${labels.installationYes ?? labels.installationAvailable} (${facetCount(facets.installation_available ?? [], "yes")})`}
          />
          <Checkbox
            checked={(state.installationAvailable ?? []).includes("no")}
            onChange={() => toggleListValue("installationAvailable", "no")}
            label={`${labels.installationNo ?? labels.installationAvailable} (${facetCount(facets.installation_available ?? [], "no")})`}
          />
        </fieldset>
      ) : null}

      {showElectronicsFacets && labels.brand && (facets.brand?.length ?? 0) > 0 ? (
        <fieldset className="flex flex-col gap-2 border-0 p-0">
          <legend className="mb-1 text-sm font-medium text-[var(--text)]">{labels.brand}</legend>
          {facets.brand?.map((bucket) => (
            <Checkbox
              key={bucket.value}
              checked={(state.brand ?? []).includes(bucket.value)}
              onChange={() => toggleListValue("brand", bucket.value)}
              label={`${bucket.value} (${bucket.count})`}
            />
          ))}
        </fieldset>
      ) : null}

      <fieldset className="flex flex-col gap-2 border-0 p-0">
        <legend className="mb-1 text-sm font-medium text-[var(--text)]">{labels.location}</legend>
        <Input
          type="number"
          inputMode="decimal"
          min={1}
          max={500}
          placeholder={radiusLabel}
          value={state.radiusKm ?? ""}
          onChange={(event) =>
            setState((current) => ({
              ...current,
              radiusKm: event.target.value || undefined,
            }))
          }
          aria-label={radiusLabel}
        />
      </fieldset>

      <div className="flex flex-col gap-2">
        <Button
          type="button"
          disabled={isPending}
          loading={isPending}
          loadingLabel={labels.apply}
          onClick={() => {
            if (state.radiusKm && (!state.lat || !state.lng) && navigator.geolocation) {
              navigator.geolocation.getCurrentPosition(
                (position) => {
                  const withLocation: PlpFilterState = {
                    ...state,
                    lat: String(position.coords.latitude),
                    lng: String(position.coords.longitude),
                  };
                  setState(withLocation);
                  applyPriceValidated(withLocation);
                },
                () => applyPriceValidated(state),
              );
              return;
            }
            applyPriceValidated(state);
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
            const cleared: PlpFilterState = {
              condition: [],
              availability: [],
              installationAvailable: [],
              brand: [],
            };
            setState(cleared);
            // Never re-apply URL cursor after clear — progressive load must reset.
            const params = new URLSearchParams();
            if (sortParam) {
              params.set("sort", sortParam);
            }
            const query = params.toString();
            startTransition(() => {
              router.push(query ? `${pathname}?${query}` : pathname, {
                scroll: false,
              });
              onApplied?.();
            });
          }}
        >
          {labels.clear}
        </Button>
      </div>
    </aside>
  );
}
