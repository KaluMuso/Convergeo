"use client";

import dynamic from "next/dynamic";

import type { PdpDetailsTabsLabels } from "./pdp-details-tabs";
import type { ReactNode } from "react";

const PdpDetailsTabs = dynamic(
  () => import("./pdp-details-tabs").then((mod) => mod.PdpDetailsTabs),
  {
    ssr: false,
    loading: () => <div aria-hidden className="min-h-24" />,
  },
);

type LazyPdpDetailsTabsProps = {
  labels: PdpDetailsTabsLabels;
  hasOverview: boolean;
  overviewPanel: ReactNode;
  specsPanel: ReactNode;
  reviewsPanel: ReactNode;
};

export function LazyPdpDetailsTabs(props: LazyPdpDetailsTabsProps) {
  return <PdpDetailsTabs {...props} />;
}
