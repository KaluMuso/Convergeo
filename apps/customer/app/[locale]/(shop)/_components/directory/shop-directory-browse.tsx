"use client";

import { useCallback, useMemo } from "react";

import {
  ProgressiveLoadControls,
  type ProgressiveLoadControlsLabels,
} from "../progressive-load/progressive-load-controls";
import { useProgressiveLoad } from "../progressive-load/use-progressive-load";

import { mapDirectoryVendor, type DirectoryVendorWire } from "./directory-wire";
import {
  ShopDirectoryGrid,
  type ShopDirectoryGridLabels,
  type ShopDirectoryVendor,
} from "./shop-directory-grid";

type DirectoryPageResponse = {
  items: DirectoryVendorWire[];
  total: number;
};

export type ShopDirectoryBrowseProps = {
  locale: string;
  initialVendors: ShopDirectoryVendor[];
  /** Two templates holding {count}, from the translated shop product plural. */
  productCount: { one: string; other: string };
  apiBaseUrl: string;
  /** Directory filters (q, category, location, badges) without page or page_size. */
  queryString: string;
  /** The page the server rendered (1-based). */
  page: number;
  pageSize: number;
  total: number;
  gridLabels: Omit<ShopDirectoryGridLabels, "formatNear"> & {
    /** ICU template such as "near {landmark}". */
    nearLandmark: string;
  };
  controlLabels: ProgressiveLoadControlsLabels;
};

/**
 * Shops directory with scroll loading. The server renders the first page (and
 * keeps real page links for search engines); this loads the following pages
 * from the same `page` / `page_size` API the pager uses.
 */
export function ShopDirectoryBrowse({
  locale,
  initialVendors,
  productCount,
  apiBaseUrl,
  queryString,
  page,
  pageSize,
  total,
  gridLabels,
  controlLabels,
}: ShopDirectoryBrowseProps) {
  const initialCursor = page * pageSize < total ? String(page + 1) : null;
  const resetKey = `${locale}|${queryString}|${page}|${total}`;

  const fetchPage = useCallback(
    async (cursor: string, signal: AbortSignal) => {
      const params = new URLSearchParams(queryString);
      params.set("page", cursor);
      params.set("page_size", String(pageSize));
      const response = await fetch(`${apiBaseUrl}/directory?${params.toString()}`, { signal });
      if (!response.ok) {
        throw new Error(`Directory load failed (${response.status})`);
      }
      const body = (await response.json()) as DirectoryPageResponse;
      const current = Number.parseInt(cursor, 10);
      return {
        items: body.items.map((vendor) => mapDirectoryVendor(vendor, productCount)),
        nextCursor: current * pageSize < body.total ? String(current + 1) : null,
      };
    },
    [apiBaseUrl, pageSize, productCount, queryString],
  );

  const { items, status, hasMore, lastAppendedCount, hasLoadedMore, loadMore, sentinelRef } =
    useProgressiveLoad<ShopDirectoryVendor>({
      initialItems: initialVendors,
      initialCursor,
      resetKey,
      fetchPage,
    });

  const labels = useMemo<ShopDirectoryGridLabels>(
    () => ({
      ...gridLabels,
      formatNear: (landmark) => gridLabels.nearLandmark.replace(/\{landmark\}/g, landmark),
    }),
    [gridLabels],
  );

  return (
    <>
      <ShopDirectoryGrid locale={locale} vendors={items} labels={labels} />
      <ProgressiveLoadControls
        status={status}
        hasMore={hasMore}
        lastAppendedCount={lastAppendedCount}
        hasLoadedMore={hasLoadedMore}
        labels={controlLabels}
        onLoadMore={loadMore}
        sentinelRef={sentinelRef}
        testIdPrefix="directory"
      />
    </>
  );
}
