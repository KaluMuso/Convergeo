import { loadNamespace, type Locale } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";

import { readLeadTimePhrases } from "../../_components/sale-quantity";

import type { CartPageLabels } from "../../_components/cart/vendor-groups";

export async function resolveCartShellCopy(locale: string): Promise<{
  title: string;
  loading: string;
  trust: string;
  emptyTrust: { escrow: string; delivery: string; pickup: string };
}> {
  const checkoutMessages = await loadNamespace(locale as Locale, "checkout");
  const t = createTranslator({
    locale,
    messages: { checkout: checkoutMessages } as AbstractIntlMessages,
    namespace: "checkout",
  });
  return {
    title: t("cart.title"),
    loading: t("cart.loading"),
    trust: t("checkout.payment.escrowExplainer"),
    emptyTrust: {
      escrow: t("cart.emptyTrustEscrow"),
      delivery: t("cart.emptyTrustDelivery"),
      pickup: t("cart.emptyTrustPickup"),
    },
  };
}

export async function buildCartPageLabels(locale: string): Promise<CartPageLabels> {
  const checkoutMessages = await loadNamespace(locale as Locale, "checkout");
  const messages = {
    checkout: checkoutMessages,
  } as AbstractIntlMessages;
  const t = createTranslator({ locale, messages, namespace: "checkout" });
  const raw = (key: string) => String(t.raw(key));

  return {
    title: t("cart.title"),
    loading: t("cart.loading"),
    emptyTitle: t("cart.emptyTitle"),
    emptyBody: t("cart.emptyBody"),
    emptyTrust: {
      escrow: t("cart.emptyTrustEscrow"),
      delivery: t("cart.emptyTrustDelivery"),
      pickup: t("cart.emptyTrustPickup"),
    },
    browseCta: t("cart.browseCta"),
    emptyReturnsCta: t("cart.emptyReturnsCta"),
    subtotal: t("cart.subtotal"),
    total: t("cart.total"),
    checkoutCta: t("cart.checkoutCta"),
    updateError: t("cart.updateError"),
    loadErrorTitle: t("cart.loadErrorTitle"),
    loadErrorBody: t("cart.loadErrorBody"),
    loadErrorRetry: t("cart.loadErrorRetry"),
    multiSellerNote: t("cart.multiSellerNote"),
    escrowTeaser: t("cart.escrowTeaser"),
    escrowSteps: [t("cart.escrowStep1"), t("cart.escrowStep2"), t("cart.escrowStep3")],
    stockUnavailableNotice: t("cart.stockUnavailableNotice"),
    unavailableRecovery: {
      title: t("cart.unavailableRecoveryTitle"),
      body: t("cart.unavailableRecoveryBody"),
      removeCta: t("cart.removeUnavailableCta"),
      removingCta: t("cart.removingUnavailableCta"),
      conflictLine: raw("cart.unavailableConflictLine"),
      conflictLineLabel: t("cart.unavailableInactiveLine"),
    },
    checkoutEmptyNotice: t("checkout.emptyCart"),
    reservationExpiredNotice: t("checkout.reservationExpired"),
    summaryHeading: t("cart.summaryHeading"),
    offerSavings: t("cart.offerSavings"),
    tickets: {
      typeProducts: t("cart.types.products"),
      typeEventTickets: t("cart.types.eventTickets"),
      line: raw("cart.tickets.line"),
      remove: t("cart.tickets.remove"),
      removeLabel: raw("cart.tickets.removeLabel"),
      unavailable: t("cart.tickets.unavailable"),
      platformFee: t("cart.tickets.platformFee"),
      prepaidOnly: t("cart.tickets.prepaidOnly"),
    },
    vendor: {
      vendorGroup: t("cart.vendorGroup"),
      vendorSubtotal: raw("cart.vendorSubtotal"),
      deliveryEligible: t("cart.deliveryEligible"),
      deliveryHint: raw("cart.deliveryHint"),
      deliveryThreshold: raw("cart.deliveryThreshold"),
      deliveryScopeNote: t("cart.deliveryScopeNote"),
      freeDeliveryProgress: raw("cart.freeDeliveryProgress"),
      freeDeliveryUnlocked: t("cart.freeDeliveryUnlocked"),
      sellerIndex: raw("cart.sellerIndex"),
      offerGift: raw("cart.offerGift"),
      offerGiftWorth: raw("cart.offerGiftWorth"),
    },
    line: {
      decrease: t("cart.qtyDecrease"),
      increase: t("cart.qtyIncrease"),
      value: raw("cart.qtyValue"),
      updating: t("cart.updating"),
      decreaseSymbol: t("cart.qtyDecreaseSymbol"),
      increaseSymbol: t("cart.qtyIncreaseSymbol"),
      unitPrice: raw("cart.unitPrice"),
      unitPriceMeasured: raw("cart.unitPriceMeasured"),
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
      lineTotal: raw("cart.lineTotal"),
      wholesaleMoq: raw("cart.cartWholesaleMoq"),
      quotedPriceBadge: t("cart.quotedPriceBadge"),
      remove: t("cart.remove"),
      untitledItem: t("cart.untitledItem"),
      removeLabel: raw("cart.removeLabel"),
      saveForLater: t("cart.saveForLater"),
      saveForLaterLabel: raw("cart.saveForLaterLabel"),
      outOfStockLine: t("cart.outOfStockLine"),
      variantOption: raw("variant.option"),
      variantSeparator: raw("variant.separator"),
      offerSaving: raw("cart.offerSaving"),
    },
    notices: {
      title: t("cart.noticesTitle"),
      priceChanged: raw("cart.noticePriceChanged"),
      outOfStock: t("cart.noticeOutOfStock"),
      qtyReduced: raw("cart.noticeQtyReduced"),
    },
    pilotOrderLimitTemplate: raw("cart.pilotOrderLimit"),
  };
}
