"use client";

import { useEffect, useState, type ComponentType, type ReactNode } from "react";

import { CartPageSkeleton } from "./cart-page-skeleton";

import type { CartPageLabels } from "./vendor-groups";

type CartViewProps = {
  locale: string;
  labels: CartPageLabels;
  omitPageHeader?: boolean;
  wishlistEnabled?: boolean;
};

const loadCartView = () => import("./vendor-groups").then((mod) => mod.CartPageView);

// Start fetching the cart chunk as soon as this module evaluates in the browser,
// instead of waiting for hydration to reach a dynamic() boundary.
const earlyLoad: Promise<ComponentType<CartViewProps>> | null =
  typeof window === "undefined" ? null : loadCartView();

type Props = {
  locale: string;
  labels: CartPageLabels;
  wishlistEnabled?: boolean;
  /** Server-rendered first paint (skeleton + trust list); kept out of the client bundle. */
  fallback?: ReactNode;
};

/**
 * Full cart surface (store, line items, summaries) off the `/cart` entry JS;
 * the route keeps a server-painted title and escrow line (page shell) for LCP. Client-only
 * view: the server and first client render both show the skeleton.
 */
export function LazyCartPageView({ locale, labels, wishlistEnabled = true, fallback }: Props) {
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

  if (!View) return <>{fallback ?? <CartPageSkeleton omitTitle />}</>;
  return <View locale={locale} labels={labels} omitPageHeader wishlistEnabled={wishlistEnabled} />;
}
