"use client";

import dynamic from "next/dynamic";

import type { ReactNode } from "react";

// The loader (and the i18n namespace map it pulls in) stays out of first-load JS.
const CheckoutMessagesBoundary = dynamic(() => import("./checkout-messages-boundary"), {
  ssr: false,
});

/** Supplies the `checkout` namespace to a client subtree after hydration. */
export function LazyCheckoutMessages({
  locale,
  children,
}: {
  locale: string;
  children: ReactNode;
}) {
  return <CheckoutMessagesBoundary locale={locale}>{children}</CheckoutMessagesBoundary>;
}
