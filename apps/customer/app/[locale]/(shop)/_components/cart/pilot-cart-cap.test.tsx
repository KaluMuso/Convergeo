// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";

import type { CartLine, CartResponse, VendorGroup } from "./mini-cart-drawer";

const storeState = {
  cart: null as CartResponse | null,
  notices: [] as never[],
  loading: false,
  loadError: false,
};

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(""),
}));

vi.mock("../../../../../lib/customer-session", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../../../../lib/customer-session")>();
  return {
    ...actual,
    initializeCustomerSession: vi.fn(() => Promise.resolve()),
  };
});

const storefrontCap = vi.hoisted(() => ({ pilotMaxOrderNgwee: 100_000 as number | null }));

vi.mock("../../../../../lib/storefront-config", () => ({
  fetchStorefrontConfigClient: vi.fn(() =>
    Promise.resolve({
      freeDeliveryThresholdNgwee: null,
      lowStockThreshold: null,
      coupons: false,
      giftOrders: false,
      birthdays: false,
      servicesLive: false,
      eventsLive: false,
      pilotMaxOrderNgwee: storefrontCap.pilotMaxOrderNgwee,
    }),
  ),
}));

vi.mock("./mini-cart-drawer", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./mini-cart-drawer")>();
  return {
    ...actual,
    useCartStore: () => storeState,
    useCartActions: () => ({
      refresh: vi.fn(),
      addItem: vi.fn(),
      updateQty: vi.fn(),
      removeItem: vi.fn(),
      saveForLater: vi.fn(),
    }),
  };
});

const { CartPageView } = await import("./vendor-groups");

const line: CartLine = {
  id: "line-1",
  listing_id: "listing-1",
  vendor_id: "vendor-1",
  qty: 1,
  unit_price_ngwee: 105_000,
  wholesale: false,
  line_total_ngwee: 105_000,
  title_override: "Test item",
};

const group: VendorGroup = {
  vendor_id: "vendor-1",
  vendor_name: "Shop",
  items: [line],
  subtotal_ngwee: 105_000,
  delivery_eligible: true,
};

const cart: CartResponse = {
  cart_id: "cart-1",
  items: [line],
  vendor_groups: [group],
  subtotal_ngwee: 105_000,
  conflicts: [],
};

const cartMessages = checkoutMessages.cart;

const labels = {
  title: cartMessages.title,
  loading: cartMessages.loading,
  emptyTitle: cartMessages.emptyTitle,
  emptyBody: cartMessages.emptyBody,
  emptyTrust: {
    escrow: cartMessages.emptyTrustEscrow,
    delivery: cartMessages.emptyTrustDelivery,
    pickup: cartMessages.emptyTrustPickup,
  },
  browseCta: cartMessages.browseCta,
  emptyReturnsCta: cartMessages.emptyReturnsCta as string,
  itemCount: cartMessages.itemCount,
  subtotal: cartMessages.subtotal,
  total: cartMessages.total,
  checkoutCta: cartMessages.checkoutCta,
  updateError: cartMessages.updateError,
  loadErrorTitle: cartMessages.loadErrorTitle,
  loadErrorBody: cartMessages.loadErrorBody,
  loadErrorRetry: cartMessages.loadErrorRetry,
  multiSellerNote: cartMessages.multiSellerNote,
  escrowTeaser: cartMessages.escrowTeaser,
  escrowSteps: ["You pay", "Held by Convergeo", "Released"] as string[],
  stockUnavailableNotice: cartMessages.stockUnavailableNotice,
  unavailableRecovery: {
    title: cartMessages.unavailableRecoveryTitle,
    body: cartMessages.unavailableRecoveryBody,
    removeCta: cartMessages.removeUnavailableCta,
    removingCta: cartMessages.removingUnavailableCta,
    conflictLine: cartMessages.unavailableConflictLine,
    conflictLineLabel: cartMessages.unavailableInactiveLine,
  },
  checkoutEmptyNotice: checkoutMessages.checkout.emptyCart as string,
  reservationExpiredNotice: "Your reservation expired — items were returned to your cart.",
  summaryHeading: cartMessages.summaryHeading,
  vendor: {
    vendorGroup: cartMessages.vendorGroup,
    vendorSubtotal: cartMessages.vendorSubtotal,
    deliveryEligible: cartMessages.deliveryEligible,
    deliveryHint: cartMessages.deliveryHint,
    deliveryThreshold: cartMessages.deliveryThreshold,
    deliveryScopeNote: cartMessages.deliveryScopeNote,
    freeDeliveryProgress: cartMessages.freeDeliveryProgress,
    freeDeliveryUnlocked: cartMessages.freeDeliveryUnlocked,
    sellerIndex: cartMessages.sellerIndex,
  },
  line: {
    decrease: cartMessages.qtyDecrease,
    increase: cartMessages.qtyIncrease,
    value: cartMessages.qtyValue,
    updating: cartMessages.updating,
    decreaseSymbol: "-",
    increaseSymbol: "+",
    unitPrice: cartMessages.unitPrice,
    unitPriceMeasured: cartMessages.unitPriceMeasured,
    saleUnits: cartMessages.saleUnits,
    madeToOrderLeadTime: cartMessages.madeToOrderLeadTime,
    lineTotal: cartMessages.lineTotal,
    quotedPriceBadge: cartMessages.quotedPriceBadge,
    remove: cartMessages.remove,
    removeLabel: cartMessages.removeLabel,
    saveForLater: cartMessages.saveForLater,
    saveForLaterLabel: cartMessages.saveForLaterLabel,
    outOfStockLine: cartMessages.outOfStockLine,
  },
  notices: {
    title: cartMessages.noticesTitle,
    priceChanged: cartMessages.noticePriceChanged,
    outOfStock: cartMessages.noticeOutOfStock,
    qtyReduced: cartMessages.noticeQtyReduced,
  },
  pilotOrderLimitTemplate: checkoutMessages.cart.pilotOrderLimit,
} as const;

const checkoutNamespaceMessages = {
  cart: checkoutMessages.cart,
  ...checkoutMessages.checkout,
};

function renderCart() {
  return render(
    <NextIntlClientProvider locale="en" messages={{ checkout: checkoutNamespaceMessages }}>
      <CartPageView locale="en" labels={labels} omitPageHeader />
    </NextIntlClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  storefrontCap.pilotMaxOrderNgwee = 100_000;
});

describe("cart pilot order cap", () => {
  it("disables checkout and shows the pilot limit when over the cap", async () => {
    storefrontCap.pilotMaxOrderNgwee = 100_000;
    storeState.cart = cart;
    renderCart();
    const notice = await screen.findByTestId("pilot-order-cap-notice");
    expect(notice).toHaveTextContent(
      checkoutMessages.cart.pilotOrderLimit.replace("{limit}", "K1,000.00").trim(),
    );
    expect(screen.getByTestId("cart-checkout-cta")).toBeDisabled();
    expect(screen.getByTestId("cart-checkout-cta")).toHaveAttribute(
      "aria-describedby",
      expect.stringMatching(/.+/),
    );
    // The phone bar obeys the same cap as the full summary.
    expect(screen.getByTestId("cart-bar-checkout")).toBeDisabled();
  });

  it("shows the same total on the phone bar as in the summary", async () => {
    storefrontCap.pilotMaxOrderNgwee = null;
    storeState.cart = cart;
    renderCart();
    const total = (await screen.findByTestId("cart-subtotal")).textContent ?? "";
    expect(total).not.toBe("");
    expect(screen.getByTestId("cart-sticky-bar")).toHaveTextContent(total);
  });

  it("allows checkout at exactly the cap", async () => {
    storefrontCap.pilotMaxOrderNgwee = 100_000;
    storeState.cart = {
      ...cart,
      subtotal_ngwee: 100_000,
      vendor_groups: [
        {
          ...group,
          subtotal_ngwee: 100_000,
          items: [{ ...line, line_total_ngwee: 100_000, unit_price_ngwee: 100_000 }],
        },
      ],
      items: [{ ...line, line_total_ngwee: 100_000, unit_price_ngwee: 100_000 }],
    };
    renderCart();
    await screen.findByTestId("cart-checkout-cta");
    expect(screen.queryByTestId("pilot-order-cap-notice")).not.toBeInTheDocument();
    expect(screen.getByTestId("cart-checkout-cta")).not.toBeDisabled();
  });

  it("does not block when the cap is missing", async () => {
    storefrontCap.pilotMaxOrderNgwee = null;
    storeState.cart = cart;
    renderCart();
    await screen.findByTestId("cart-checkout-cta");
    expect(screen.queryByTestId("pilot-order-cap-notice")).not.toBeInTheDocument();
    expect(screen.getByTestId("cart-checkout-cta")).not.toBeDisabled();
  });
});
