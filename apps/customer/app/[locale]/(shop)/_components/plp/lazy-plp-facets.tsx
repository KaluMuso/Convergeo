"use client";

import dynamic from "next/dynamic";

import type { FacetCounts, FacetPanelLabels } from "./facet-panel";
import type { PlpFilterState } from "./plp-filters";

const FacetPanel = dynamic(() => import("./facet-panel").then((mod) => mod.FacetPanel), {
  loading: () => (
    <div
      className="hidden min-h-48 rounded-lg border border-border bg-surface lg:block"
      aria-hidden
    />
  ),
});

const MobileFilterDrawer = dynamic(
  () => import("./mobile-filter-drawer").then((mod) => mod.MobileFilterDrawer),
  { ssr: false, loading: () => null },
);

type LazyFacetPanelProps = {
  labels: FacetPanelLabels;
  facets: FacetCounts;
  initialState: PlpFilterState;
  showElectronicsFacets?: boolean;
};

export function LazyFacetPanel(props: LazyFacetPanelProps) {
  return <FacetPanel {...props} />;
}

type LazyMobileFilterDrawerProps = LazyFacetPanelProps & {
  labels: FacetPanelLabels & {
    openFilters: string;
    filtersActive: string;
  };
};

export function LazyMobileFilterDrawer(props: LazyMobileFilterDrawerProps) {
  return <MobileFilterDrawer {...props} />;
}
