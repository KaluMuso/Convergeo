// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";
import { getApiBaseUrl } from "../../../../../lib/api-base-url";

import { closeMiniCart, resetCartClientForTests, setStoreStateForTests } from "./mini-cart-drawer";
import { MiniCartDrawer } from "./mini-cart-drawer-view";

const cap = vi.hoisted(() => ({ max: 100_000 as number | null }));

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
      pilotMaxOrderNgwee: cap.max,
    }),
  ),
}));

vi.mock("@vergeo/auth/browser-client-lazy", () => ({
  getBrowserClient: vi.fn(async () => ({
    auth: { getSession: async () => ({ data: { session: null } }) },
  })),
}));

vi.mock("../../../../../lib/api-base-url", () => ({
  getApiBaseUrl: vi.fn(() => "http://localhost:8000"),
}));

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    ...rest
  }: {
    href: string;
    children: React.ReactNode;
    [key: string]: unknown;
  }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

const labels = {
  title: checkoutMessages.cart.miniCartTitle,
  close: checkoutMessages.cart.miniCartClose,
  subtotal: checkoutMessages.cart.subtotal,
  total: checkoutMessages.cart.total,
  viewCart: checkoutMessages.cart.viewCart,
  checkoutCta: checkoutMessages.cart.checkoutCta,
  emptyTitle: checkoutMessages.cart.emptyTitle,
  emptyBody: checkoutMessages.cart.emptyBody,
  emptyTrust: {
    escrow: checkoutMessages.cart.emptyTrustEscrow,
    delivery: checkoutMessages.cart.emptyTrustDelivery,
    pickup: checkoutMessages.cart.emptyTrustPickup,
  },
  browseCta: checkoutMessages.cart.browseCta,
  emptyReturnsCta: checkoutMessages.cart.emptyReturnsCta as string,
  openCart: checkoutMessages.cart.openCart,
  loadErrorTitle: checkoutMessages.cart.loadErrorTitle,
  loadErrorBody: checkoutMessages.cart.loadErrorBody,
  loadErrorRetry: checkoutMessages.cart.loadErrorRetry,
  quantityValue: checkoutMessages.cart.qtyValue,
  saleUnits: checkoutMessages.cart.saleUnits,
  madeToOrderLeadTime: checkoutMessages.cart.madeToOrderLeadTime,
  leadTimeWhen: checkoutMessages.cart.leadTimeWhen,
};

function cartWith(subtotal: number, platformFee = 0) {
  return {
    cart_id: "cart-1",
    items: [
      {
        id: "line-1",
        listing_id: "listing-1",
        vendor_id: "vendor-1",
        qty: 1,
        unit_price_ngwee: subtotal,
        wholesale: false,
        line_total_ngwee: subtotal,
        title_override: "Test item",
      },
    ],
    vendor_groups: [],
    subtotal_ngwee: subtotal,
    platform_fee_ngwee: platformFee,
    conflicts: [],
  };
}

function renderDrawer(cart: ReturnType<typeof cartWith>) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json(cart)),
  );
  setStoreStateForTests({ cart: cart as never, drawerOpen: true });
  return render(
    <NextIntlClientProvider locale="en" messages={{ checkout: checkoutMessages }}>
      <MiniCartDrawer locale="en" labels={labels} />
    </NextIntlClientProvider>,
  );
}

beforeEach(() => {
  resetCartClientForTests();
  cap.max = 100_000;
  vi.mocked(getApiBaseUrl).mockReturnValue("http://localhost:8000");
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  closeMiniCart();
});

describe("MiniCartDrawer pilot cap notice (#1581)", () => {
  it("shows the K1,000 notice next to Checkout when the cart is above the cap", async () => {
    renderDrawer(cartWith(105_000));
    const notice = await screen.findByTestId("pilot-order-cap-notice");
    expect(notice).toHaveTextContent("at most K1,000");
    expect(screen.getByRole("link", { name: labels.checkoutCta })).toHaveAttribute(
      "aria-describedby",
      notice.id,
    );
  });

  it("counts the platform fee toward the cap, like the cart page", async () => {
    renderDrawer(cartWith(98_000, 5_000));
    expect(await screen.findByTestId("pilot-order-cap-notice")).toBeInTheDocument();
  });

  it("shows no notice at or below the cap", async () => {
    renderDrawer(cartWith(100_000));
    await screen.findByTestId("mini-cart-subtotal");
    await waitFor(() => expect(screen.queryByTestId("pilot-order-cap-notice")).toBeNull());
  });

  it("shows no notice when no cap is configured", async () => {
    cap.max = null;
    renderDrawer(cartWith(900_000));
    await screen.findByTestId("mini-cart-subtotal");
    expect(screen.queryByTestId("pilot-order-cap-notice")).toBeNull();
  });
});
