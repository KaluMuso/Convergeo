"use client";

import dynamic from "next/dynamic";
import { Suspense } from "react";

import { CheckoutEntrySkeleton } from "./checkout-entry-skeleton";

import type { CheckoutShellLabels } from "./step-fulfilment";

const CheckoutShellChunk = dynamic(
  () => import("./step-fulfilment").then((mod) => mod.CheckoutShell),
  {
    ssr: false,
    loading: () => <div aria-hidden="true" className="min-h-48" />,
  },
);

type Props = {
  locale: string;
  labels: CheckoutShellLabels;
};

/**
 * Product-cart checkout is client-only; keep the heavy shell chunk off the
 * `/checkout` entry bundle and paint the static heading skeleton first (LCP).
 */
export function CheckoutShellLazy({ locale, labels }: Props) {
  return (
    <Suspense fallback={<CheckoutEntrySkeleton labels={labels} />}>
      <CheckoutShellChunk locale={locale} labels={labels} />
    </Suspense>
  );
}
