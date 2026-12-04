"use client";

import dynamic from "next/dynamic";

import { CartPageSkeleton } from "./cart-page-skeleton";

import type { CartPageLabels } from "./vendor-groups";

const CartPageViewChunk = dynamic(() => import("./vendor-groups").then((mod) => mod.CartPageView), {
  ssr: false,
  loading: () => <CartPageSkeleton omitTitle />,
});

type Props = {
  locale: string;
  labels: CartPageLabels;
};

/**
 * Full cart surface (store, line items, summaries) off the `/cart` entry JS;
 * the route keeps a server-painted title for LCP.
 */
export function LazyCartPageView({ locale, labels }: Props) {
  return <CartPageViewChunk locale={locale} labels={labels} omitPageHeader />;
}
