"use client";

import dynamic from "next/dynamic";
import { useTranslations } from "next-intl";

import { readLeadTimePhrases } from "../sale-quantity";

const CartHostSlot = dynamic(() => import("./cart-host-slot").then((mod) => mod.CartHostSlot), {
  ssr: false,
});

type LazyCartHostSlotProps = {
  locale: string;
};

/**
 * Defer mini-cart host + checkout-cart copy off the shop-layout critical path.
 * Labels resolve client-side so the server layout does not load the checkout
 * namespace on every shop route (home/PLP/PDP/checkout LCP).
 */
export function LazyCartHostSlot({ locale }: LazyCartHostSlotProps) {
  const t = useTranslations("checkout");
  // Messages that still carry `{…}` placeholders are read raw — the drawer
  // interpolates them; `t()` cannot format them without values and would fall
  // back to the bare key path.
  const raw = (key: string) => String(t.raw(key));
  return (
    <CartHostSlot
      locale={locale}
      labels={{
        title: t("cart.miniCartTitle"),
        close: t("cart.miniCartClose"),
        subtotal: t("cart.subtotal"),
        total: t("cart.total"),
        viewCart: t("cart.viewCart"),
        checkoutCta: t("cart.checkoutCta"),
        emptyTitle: t("cart.emptyTitle"),
        emptyBody: t("cart.emptyBody"),
        emptyTrust: {
          escrow: t("cart.emptyTrustEscrow"),
          delivery: t("cart.emptyTrustDelivery"),
          pickup: t("cart.emptyTrustPickup"),
        },
        browseCta: t("cart.browseCta"),
        emptyReturnsCta: t("cart.emptyReturnsCta"),
        openCart: t("cart.openCart"),
        loadErrorTitle: t("cart.loadErrorTitle"),
        loadErrorBody: t("cart.loadErrorBody"),
        loadErrorRetry: t("cart.loadErrorRetry"),
        quantityValue: raw("cart.qtyValue"),
        saleUnits: {
          each: t("cart.saleUnits.each"),
          metre: t("cart.saleUnits.metre"),
          kg: t("cart.saleUnits.kg"),
          litre: t("cart.saleUnits.litre"),
          bag: t("cart.saleUnits.bag"),
          sqm: t("cart.saleUnits.sqm"),
        },
        madeToOrderLeadTime: raw("cart.madeToOrderLeadTime"),
        leadTimeWhen: readLeadTimePhrases((form) => raw(`cart.leadTimeWhen.${form}`)),
      }}
    />
  );
}
