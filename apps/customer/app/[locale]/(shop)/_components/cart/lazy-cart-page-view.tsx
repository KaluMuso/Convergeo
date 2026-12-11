"use client";

import { useEffect, useState, type ComponentType } from "react";

import { CartEmptyTrustList } from "./cart-empty-trust-list";
import { CartPageSkeleton } from "./cart-page-skeleton";

import type { CartPageLabels } from "./vendor-groups";

type CartViewProps = { locale: string; labels: CartPageLabels; omitPageHeader?: boolean };

const loadCartView = () => import("./vendor-groups").then((mod) => mod.CartPageView);

// Start fetching the cart chunk as soon as this module evaluates in the browser,
// instead of waiting for hydration to reach a dynamic() boundary.
const earlyLoad: Promise<ComponentType<CartViewProps>> | null =
  typeof window === "undefined" ? null : loadCartView();

type Props = {
  locale: string;
  labels: CartPageLabels;
};

/**
 * Full cart surface (store, line items, summaries) off the `/cart` entry JS;
 * the route keeps a server-painted title and escrow line (page shell) for LCP. Client-only
 * view: the server and first client render both show the skeleton.
 */
export function LazyCartPageView({ locale, labels }: Props) {
  const [View, setView] = useState<ComponentType<CartViewProps> | null>(null);

  useEffect(() => {
    let active = true;
    void (earlyLoad ?? loadCartView()).then((component) => {
      if (active) setView(() => component);
    });
    return () => {
      active = false;
    };
  }, []);

  if (!View) {
    return (
      <CartPageSkeleton omitTitle trust={<CartEmptyTrustList labels={labels.emptyTrust} />} />
    );
  }
  return <View locale={locale} labels={labels} omitPageHeader />;
}
