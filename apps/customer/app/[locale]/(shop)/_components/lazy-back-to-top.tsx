"use client";

import dynamic from "next/dynamic";

const BackToTop = dynamic(() => import("./back-to-top").then((mod) => mod.BackToTop), {
  ssr: false,
  loading: () => null,
});

type LazyBackToTopProps = {
  label: string;
  thresholdPx?: number;
};

export function LazyBackToTop(props: LazyBackToTopProps) {
  return <BackToTop {...props} />;
}
