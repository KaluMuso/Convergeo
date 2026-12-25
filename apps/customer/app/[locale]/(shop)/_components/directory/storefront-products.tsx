"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { ListingGrid, type CatalogListing } from "../plp/listing-grid";
import {
  ProgressiveLoadControls,
  type ProgressiveLoadControlsLabels,
} from "../progressive-load/progressive-load-controls";
import {
  discardPlaceIfReloaded,
  ensureEntryId,
  loadSaver,
  readFilters,
} from "../progressive-load/progressive-load-restore";
import { useProgressiveLoad } from "../progressive-load/use-progressive-load";

import { CompareOtherShopsLink, type StorefrontCompare } from "./business-home/compare-other-shops";

export type StorefrontListing = CatalogListing & {
  categorySlug?: string | null;
  categoryName?: string | null;
  /** "Compare with other shops" — null when no other shop sells it. */
  compare?: StorefrontCompare | null;
};

type StorefrontProductsProps = {
  locale: string;
  listings: StorefrontListing[];
  gridLabels: Parameters<typeof ListingGrid>[0]["labels"];
  labels: { search: string; all: string; noMatches: string };
  /** Load-more wording. Without it the whole catalogue renders at once. */
  loadLabels?: ProgressiveLoadControlsLabels;
};

/** Saving the search text is rare, so that code loads on first use. */
function persistFilters(filters: Record<string, string | null>) {
  const id = ensureEntryId();
  if (!id) return;
  void loadSaver().then((saver) => saver?.saveFilters(id, filters));
}

/** Products shown before the shopper scrolls or presses Load more. */
export const STOREFRONT_PAGE_SIZE = 24;

type StorefrontGridProps = Pick<StorefrontProductsProps, "locale" | "gridLabels"> & {
  listings: StorefrontListing[];
  resetKey: string;
  loadLabels: ProgressiveLoadControlsLabels;
};

/**
 * A storefront returns every active listing in one response, so the extra
 * pages are cut from that list on the device: no more network, but the page
 * stays light on a long catalogue. Same scroll, retry and end behaviour as the
 * other lists.
 */
function StorefrontGrid({
  locale,
  listings,
  gridLabels,
  resetKey,
  loadLabels,
}: StorefrontGridProps) {
  const firstPage = useMemo(() => listings.slice(0, STOREFRONT_PAGE_SIZE), [listings]);
  const fetchPage = useCallback(
    async (cursor: string) => {
      const start = Number.parseInt(cursor, 10);
      const end = start + STOREFRONT_PAGE_SIZE;
      return {
        items: listings.slice(start, end),
        nextCursor: end < listings.length ? String(end) : null,
      };
    },
    [listings],
  );
  const { items, status, hasMore, lastAppendedCount, hasLoadedMore, loadMore, sentinelRef } =
    useProgressiveLoad<StorefrontListing>({
      initialItems: firstPage,
      initialCursor: listings.length > STOREFRONT_PAGE_SIZE ? String(STOREFRONT_PAGE_SIZE) : null,
      resetKey,
      fetchPage,
    });

  return (
    <>
      <ListingGrid
        locale={locale}
        listings={items}
        labels={gridLabels}
        renderFooter={(listing) => {
          const compare = (listing as StorefrontListing).compare;
          return compare ? <CompareOtherShopsLink compare={compare} /> : null;
        }}
      />
      <ProgressiveLoadControls
        status={status}
        hasMore={hasMore}
        lastAppendedCount={lastAppendedCount}
        hasLoadedMore={hasLoadedMore}
        labels={loadLabels}
        onLoadMore={loadMore}
        sentinelRef={sentinelRef}
        testIdPrefix="storefront"
      />
    </>
  );
}

/**
 * Products tab on /v/[slug]: in-store search + category chips over the
 * vendor's listings (client-side — a storefront returns all active listings).
 */
export function StorefrontProducts({
  locale,
  listings,
  gridLabels,
  labels,
  loadLabels,
}: StorefrontProductsProps) {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState<string | null>(null);

  // Back: bring the search text and category chip back with the loaded products.
  useEffect(() => {
    discardPlaceIfReloaded();
    const saved = readFilters();
    if (saved) {
      setQuery(saved.query ?? "");
      const known = listings.some((listing) => listing.categorySlug === saved.category);
      setCategory(known ? (saved.category ?? null) : null);
    }
  }, []);
  const changeQuery = (value: string) => {
    setQuery(value);
    persistFilters({ query: value, category });
  };
  const changeCategory = (value: string | null) => {
    if (value === category) return;
    setCategory(value);
    persistFilters({ query, category: value });
  };

  const categories = useMemo(() => {
    const seen = new Map<string, { name: string; count: number }>();
    for (const listing of listings) {
      if (listing.categorySlug && listing.categoryName) {
        const entry = seen.get(listing.categorySlug) ?? {
          name: listing.categoryName,
          count: 0,
        };
        entry.count += 1;
        seen.set(listing.categorySlug, entry);
      }
    }
    return [...seen.entries()].sort((a, b) => b[1].count - a[1].count);
  }, [listings]);

  const visible = useMemo(() => {
    const needle = query.trim().toLocaleLowerCase();
    return listings.filter(
      (listing) =>
        (!category || listing.categorySlug === category) &&
        (!needle || listing.title.toLocaleLowerCase().includes(needle)),
    );
  }, [category, listings, query]);

  const chip = (active: boolean) =>
    `inline-flex min-h-11 shrink-0 items-center rounded-pill border px-3.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:shadow-focusRing ${
      active
        ? "border-primary bg-primary text-[var(--primary-btn-fg)]"
        : "border-border bg-surface text-text-2 hover:border-primary hover:text-primary"
    }`;

  return (
    <div className="flex w-full max-w-[1400px] flex-col gap-3" data-testid="storefront-products">
      <div className="flex flex-col gap-2 md:flex-row md:items-center">
        <label className="relative min-w-0 md:w-72 md:shrink-0">
          <span className="sr-only">{labels.search}</span>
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
            onChange={(event) => changeQuery(event.target.value)}
            placeholder={labels.search}
            className="min-h-11 w-full rounded-pill border border-border bg-surface pl-10 pr-4 text-sm text-text placeholder:text-text-3 focus:border-primary focus:outline-none"
          />
        </label>
        {categories.length > 1 ? (
          <div
            role="group"
            aria-label={labels.all}
            className="-mx-1 flex min-w-0 gap-1.5 overflow-x-auto px-1 [scrollbar-width:none]"
          >
            <button
              type="button"
              aria-pressed={category === null}
              onClick={() => changeCategory(null)}
              className={chip(category === null)}
            >
              {labels.all}
            </button>
            {categories.map(([slug, entry]) => (
              <button
                key={slug}
                type="button"
                aria-pressed={category === slug}
                onClick={() => changeCategory(category === slug ? null : slug)}
                className={chip(category === slug)}
              >
                {entry.name}
              </button>
            ))}
          </div>
        ) : null}
      </div>
      {visible.length === 0 ? (
        <p role="status" className="m-0 py-6 text-center text-sm text-text-2">
          {labels.noMatches}
        </p>
      ) : loadLabels ? (
        <StorefrontGrid
          locale={locale}
          listings={visible}
          gridLabels={gridLabels}
          resetKey={`${category ?? ""}|${query.trim()}|${visible.length}`}
          loadLabels={loadLabels}
        />
      ) : (
        <ListingGrid
          locale={locale}
          listings={visible}
          labels={gridLabels}
          renderFooter={(listing) => {
            const compare = (listing as StorefrontListing).compare;
            return compare ? <CompareOtherShopsLink compare={compare} /> : null;
          }}
        />
      )}
    </div>
  );
}
