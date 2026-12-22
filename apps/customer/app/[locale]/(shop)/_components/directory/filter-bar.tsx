"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useTransition } from "react";

export type DirectoryFacetOption = {
  value: string;
  label: string;
};

export type DirectoryFilterLabels = {
  heading: string;
  searchPlaceholder: string;
  category: string;
  location: string;
  badges: string;
  allCategories: string;
  allLocations: string;
  preferred: string;
  verified: string;
  clear: string;
};

type FilterBarProps = {
  locale: string;
  categoryOptions: DirectoryFacetOption[];
  locationOptions: DirectoryFacetOption[];
  labels: DirectoryFilterLabels;
  initialQuery: string;
  initialCategory: string;
  initialLocation: string;
  initialBadges: string[];
};

function badgesParam(preferred: boolean, verified: boolean): string | null {
  const badges = [preferred ? "preferred" : null, verified ? "verified" : null]
    .filter(Boolean)
    .join(",");
  return badges || null;
}

export function FilterBar({
  locale,
  categoryOptions,
  locationOptions,
  labels,
  initialQuery,
  initialCategory,
  initialLocation,
  initialBadges,
}: FilterBarProps) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [isPending, startTransition] = useTransition();

  const [query, setQuery] = useState(initialQuery);
  const [category, setCategory] = useState(initialCategory);
  const [location, setLocation] = useState(initialLocation);
  const [preferred, setPreferred] = useState(initialBadges.includes("preferred"));
  const [verified, setVerified] = useState(initialBadges.includes("verified"));

  const initialBadgesKey = initialBadges.join(",");
  useEffect(() => {
    setQuery(initialQuery);
    setCategory(initialCategory);
    setLocation(initialLocation);
    setPreferred(initialBadges.includes("preferred"));
    setVerified(initialBadges.includes("verified"));
  }, [initialQuery, initialCategory, initialLocation, initialBadgesKey]);

  const updateParams = useCallback(
    (updates: Record<string, string | null>) => {
      const params = new URLSearchParams(searchParams.toString());
      for (const [key, value] of Object.entries(updates)) {
        if (!value) {
          params.delete(key);
        } else {
          params.set(key, value);
        }
      }
      params.delete("page");
      const next = params.toString();
      startTransition(() => {
        router.push(next ? `${pathname}?${next}` : pathname);
      });
    },
    [pathname, router, searchParams],
  );

  const pushFilters = useCallback(
    (overrides: {
      q?: string;
      category?: string;
      location?: string;
      preferred?: boolean;
      verified?: boolean;
    }) => {
      const nextQuery = overrides.q ?? query;
      const nextCategory = overrides.category ?? category;
      const nextLocation = overrides.location ?? location;
      const nextPreferred = overrides.preferred ?? preferred;
      const nextVerified = overrides.verified ?? verified;

      updateParams({
        q: nextQuery.trim() || null,
        category: nextCategory || null,
        location: nextLocation || null,
        badges: badgesParam(nextPreferred, nextVerified),
      });
    },
    [category, location, preferred, query, updateParams, verified],
  );

  const searchDebounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    if (query === initialQuery) {
      return undefined;
    }
    if (searchDebounceRef.current) {
      clearTimeout(searchDebounceRef.current);
    }
    searchDebounceRef.current = setTimeout(() => {
      pushFilters({ q: query });
    }, 350);
    return () => {
      if (searchDebounceRef.current) {
        clearTimeout(searchDebounceRef.current);
      }
    };
  }, [query, initialQuery, pushFilters]);

  const onClear = () => {
    setQuery("");
    setCategory("");
    setLocation("");
    setPreferred(false);
    setVerified(false);
    startTransition(() => {
      router.push(`/${locale}/vendors`);
    });
  };

  const chipClass = (active: boolean) =>
    [
      "inline-flex min-h-11 shrink-0 cursor-pointer items-center rounded-pill border px-3.5 text-sm font-medium transition-colors",
      active
        ? "border-primary bg-primary-tint text-primary-deep"
        : "border-border bg-surface text-text hover:border-primary/60",
    ].join(" ");

  return (
    <div
      className="flex flex-wrap items-center gap-2"
      aria-busy={isPending}
      aria-label={labels.heading}
      data-testid="directory-filter-bar"
    >
      <label className="relative min-w-0 flex-1 basis-full sm:basis-64">
        <span className="sr-only">{labels.searchPlaceholder}</span>
        <svg
          aria-hidden
          viewBox="0 0 24 24"
          className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-text-3"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
        >
          <circle cx="11" cy="11" r="7" />
          <path d="M20 20l-3-3" />
        </svg>
        <input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder={labels.searchPlaceholder}
          className="min-h-11 w-full rounded-pill border border-border bg-surface pl-10 pr-4 text-sm text-text placeholder:text-text-3 focus:border-primary focus:outline-none"
        />
      </label>

      <label className="min-w-0 max-w-full shrink-0">
        <span className="sr-only">{labels.category}</span>
        <select
          value={category}
          onChange={(event) => {
            const value = event.target.value;
            setCategory(value);
            pushFilters({ category: value });
          }}
          className="min-h-11 w-full max-w-full min-w-0 shrink-0 rounded-pill border border-border bg-surface px-3.5 text-sm font-medium text-text focus:border-primary focus:outline-none"
        >
          <option value="">{labels.allCategories}</option>
          {categoryOptions.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      </label>

      <label className="min-w-0 max-w-full shrink-0">
        <span className="sr-only">{labels.location}</span>
        <select
          value={location}
          onChange={(event) => {
            const value = event.target.value;
            setLocation(value);
            pushFilters({ location: value });
          }}
          className="min-h-11 w-full max-w-full min-w-0 shrink-0 rounded-pill border border-border bg-surface px-3.5 text-sm font-medium text-text focus:border-primary focus:outline-none"
        >
          <option value="">{labels.allLocations}</option>
          {locationOptions.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      </label>

      <fieldset className="m-0 flex shrink-0 items-center gap-2 border-0 p-0">
        <legend className="sr-only">{labels.badges}</legend>
        <button
          type="button"
          aria-pressed={verified}
          className={chipClass(verified)}
          onClick={() => {
            const next = !verified;
            setVerified(next);
            pushFilters({ verified: next });
          }}
        >
          {labels.verified}
        </button>
        <button
          type="button"
          aria-pressed={preferred}
          className={chipClass(preferred)}
          onClick={() => {
            const next = !preferred;
            setPreferred(next);
            pushFilters({ preferred: next });
          }}
        >
          {labels.preferred}
        </button>
      </fieldset>

      <button
        type="button"
        onClick={onClear}
        className="inline-flex min-h-11 shrink-0 items-center rounded-pill px-3 text-sm font-medium text-text-2 hover:text-text"
      >
        {labels.clear}
      </button>
    </div>
  );
}
