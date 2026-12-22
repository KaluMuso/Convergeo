"use client";

import dynamic from "next/dynamic";

import type { HomeRecentlyViewedRailLabels } from "../home-recently-viewed-rail";

const HomeRecentlyViewedRail = dynamic(
  () => import("../home-recently-viewed-rail").then((mod) => mod.HomeRecentlyViewedRail),
  { ssr: false, loading: () => null },
);

const BackToTop = dynamic(() => import("../back-to-top").then((mod) => mod.BackToTop), {
  ssr: false,
  loading: () => null,
});

type LazyHomeRecentlyViewedRailProps = {
  locale: string;
  labels: HomeRecentlyViewedRailLabels;
};

export function LazyHomeRecentlyViewedRail(props: LazyHomeRecentlyViewedRailProps) {
  return <HomeRecentlyViewedRail {...props} />;
}

type LazyHomeBackToTopProps = {
  label: string;
};

export function LazyHomeBackToTop(props: LazyHomeBackToTopProps) {
  return <BackToTop {...props} />;
}
