import { loadNamespace, type Locale } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";

export type MergeRecoveryLabels = {
  title: string;
  body: string;
  conflictLine: string;
  priceLine: string;
  unnamedItem: string;
  priceNeedsReview: string;
  accountChoice: string;
  guestChoice: string;
  apply: string;
  retry: string;
  signOut: string;
  failure: string;
};

/** Server-only checkout strings for the global cart merge modal (subset of `checkout`). */
export async function loadMergeRecoveryLabels(locale: Locale): Promise<MergeRecoveryLabels> {
  const checkout = await loadNamespace(locale, "checkout");
  const t = createTranslator({
    locale,
    messages: { checkout } as AbstractIntlMessages,
    namespace: "checkout",
  });
  return {
    title: t("cart.mergeRecoveryTitle"),
    body: t("cart.mergeRecoveryBody"),
    conflictLine: String(t.raw("cart.mergeConflictLine")),
    priceLine: String(t.raw("cart.mergePriceLine")),
    unnamedItem: String(t.raw("cart.mergeUnnamedItem")),
    priceNeedsReview: t("cart.mergePriceNeedsReview"),
    accountChoice: t("cart.mergeAccountChoice"),
    guestChoice: t("cart.mergeGuestChoice"),
    apply: t("cart.mergeApply"),
    retry: t("cart.mergeRetry"),
    signOut: t("cart.mergeSignOut"),
    failure: t("cart.mergeFailure"),
  };
}
