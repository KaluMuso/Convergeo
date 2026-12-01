"use client";

import { usePathname } from "next/navigation";

import { LazyCartHostSlot } from "./lazy-cart-host-slot";

type Props = {
  locale: string;
};

/**
 * Full `/cart` already mounts the cart surface — skip the mini-cart host chunk
 * there to shrink first-load JS and main-thread work on QA1-008 LCP runs.
 */
export function LazyCartHostSlotOnOtherRoutes({ locale }: Props) {
  const pathname = usePathname() ?? "";
  if (pathname.endsWith("/cart")) {
    return null;
  }
  return <LazyCartHostSlot locale={locale} />;
}
