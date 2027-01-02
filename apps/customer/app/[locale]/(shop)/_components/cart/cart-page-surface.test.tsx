// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";

import type { CartLine, CartResponse, VendorGroup } from "./mini-cart-drawer";

const PX_OR_PERCENT_ROOT_MARGIN = /^(?:-?\d+(?:\.\d+)?)(?:px|%)$/;

function assertRootMarginPxOrPercent(rootMargin?: string) {
  if (!rootMargin?.trim()) {
    return;
  }
  for (const token of rootMargin.trim().split(/\s+/)) {
    if (!PX_OR_PERCENT_ROOT_MARGIN.test(token)) {
      throw new TypeError(
        `IntersectionObserver rootMargin must use px or % tokens only (got "${token}")`,
      );
    }
  }
}

type FakeIntersectionEntry = {
  isIntersecting: boolean;
  intersectionRatio?: number;
  boundingClientRect?: { bottom: number };
  rootBounds?: { bottom: number } | null;
};

type IntersectionObserverCallback = (entries: FakeIntersectionEntry[]) => void;

type ObservedIntersection = {
  callback: IntersectionObserverCallback;
  options?: IntersectionObserverInit;
};

function installStrictIntersectionObserverStub(store: ObservedIntersection[]) {
  class FakeIntersectionObserver {
    constructor(callback: IntersectionObserverCallback, options?: IntersectionObserverInit) {
      assertRootMarginPxOrPercent(options?.rootMargin);
      store.push({ callback, options });
    }
    observe() {}
    disconnect() {}
  }
  vi.stubGlobal("IntersectionObserver", FakeIntersectionObserver);
  return FakeIntersectionObserver;
}

/**
 * Cart page surface contract (Run #68 regression).
 *
 * `data-testid="cart-page"` was added when the Cart body was a single
 * unconditional render, then silently lost when that render was split into the
 * loading / load-error / empty / populated branches — every one of which
 * returns early. Run #68's failing screenshots showed a fully healthy, populated
 * Cart while `getByTestId("cart-page")` still found nothing, because the
 * attribute simply no longer existed anywhere in the tree.
 *
 * These tests assert the surface marker across ALL FOUR states, so a future
 * branch split cannot quietly drop it again. They deliberately assert the
 * canonical testid itself — not a weaker fallback selector.
 */

const storeState = {
  cart: null as CartResponse | null,
  notices: [] as never[],
  loading: true,
  loadError: false,
};

const refresh = vi.fn(async () => null);
const updateQty = vi.fn(async () => null);
const removeItem = vi.fn(async () => null);
const saveForLater = vi.fn(async () => null);

let searchQuery = "";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(searchQuery),
}));

vi.mock("../../../../../lib/customer-session", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../../../../lib/customer-session")>();
  return {
    ...actual,
    initializeCustomerSession: vi.fn(() => Promise.resolve()),
  };
});

vi.mock("./mini-cart-drawer", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./mini-cart-drawer")>();
  return {
    ...actual,
    useCartStore: () => storeState,
    useCartActions: () => ({
      refresh,
      addItem: vi.fn(),
      updateQty,
      removeItem,
      saveForLater,
    }),
  };
});

const { CartPageView } = await import("./vendor-groups");

/**
 * `cart.itemCount` is an ICU plural, so CartPageBody formats it itself against
 * the checkout namespace rather than interpolating a template label — mirror
 * the shop layout's client provider, matching mini-cart-drawer.test.tsx.
 */
function renderInIntl(ui: React.ReactElement) {
  return render(
    <NextIntlClientProvider locale="en" messages={{ checkout: checkoutMessages }}>
      {ui}
    </NextIntlClientProvider>,
  );
}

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
  escrowSteps: ["You pay", "Held by Convergeo", "Released"],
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
  pilotOrderLimitTemplate: checkoutMessages.checkout.payment.pilotOrderLimit,
  miniCart: {
    title: cartMessages.title,
    close: cartMessages.miniCartClose,
    viewCart: cartMessages.viewCart,
    checkout: cartMessages.checkoutCta,
    empty: cartMessages.emptyTitle,
    emptyBody: cartMessages.emptyBody,
    emptyTrust: {
      escrow: cartMessages.emptyTrustEscrow,
      delivery: cartMessages.emptyTrustDelivery,
      pickup: cartMessages.emptyTrustPickup,
    },
    browseCta: cartMessages.browseCta,
    emptyReturnsCta: cartMessages.emptyReturnsCta as string,
    subtotal: cartMessages.subtotal,
    vendorGroup: cartMessages.vendorGroup,
    loadError: cartMessages.loadErrorTitle,
    retry: cartMessages.loadErrorRetry,
    addedToCart: cartMessages.added,
    openCart: cartMessages.openCart,
  },
} as unknown as Parameters<typeof CartPageView>[0]["labels"];

const sampleLine: CartLine = {
  id: "line-1",
  listing_id: "listing-1",
  vendor_id: "vendor-a",
  qty: 2,
  unit_price_ngwee: 50_000,
  wholesale: false,
  line_total_ngwee: 100_000,
  title_override: "Sample phone",
};

const populatedGroup: VendorGroup = {
  vendor_id: "vendor-a",
  items: [sampleLine],
  subtotal_ngwee: 100_000,
  delivery_eligible: false,
};

const populatedCart: CartResponse = {
  cart_id: "cart-1",
  items: [sampleLine],
  vendor_groups: [populatedGroup],
  subtotal_ngwee: 100_000,
  conflicts: [],
};

const emptyCart: CartResponse = {
  cart_id: "cart-1",
  items: [],
  vendor_groups: [],
  subtotal_ngwee: 0,
  conflicts: [],
};

beforeEach(() => {
  storeState.cart = null;
  storeState.notices = [];
  storeState.loading = true;
  storeState.loadError = false;
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  searchQuery = "";
});

describe("cart held-payment ladder (pilot cash on delivery)", () => {
  it("shows the ladder while online payment is open", () => {
    storeState.loading = false;
    storeState.cart = { ...populatedCart, online_payments_open: true };
    renderInIntl(<CartPageView locale="en" labels={labels} />);
    expect(screen.getByTestId("cart-escrow-ladder")).toBeInTheDocument();
  });

  it("hides the ladder when online payment is closed", () => {
    storeState.loading = false;
    storeState.cart = { ...populatedCart, online_payments_open: false };
    renderInIntl(<CartPageView locale="en" labels={labels} />);
    expect(screen.queryByTestId("cart-escrow-ladder")).not.toBeInTheDocument();
    expect(screen.getByTestId("cart-checkout-cta")).toBeInTheDocument();
  });
});

describe("cart page surface contract", () => {
  it("marks the surface while the cart is still loading", () => {
    storeState.loading = true;
    storeState.cart = null;

    renderInIntl(<CartPageView locale="en" labels={labels} />);

    expect(screen.getByTestId("cart-page")).toBeInTheDocument();
    // Proves we are genuinely in the loading branch, not a fallback render.
    expect(screen.getByTestId("cart-loading")).toBeInTheDocument();
  });

  it("marks the surface when the cart failed to load", () => {
    storeState.loading = false;
    storeState.loadError = true;
    storeState.cart = null;

    renderInIntl(<CartPageView locale="en" labels={labels} />);

    expect(screen.getByTestId("cart-page")).toBeInTheDocument();
    expect(screen.getByTestId("cart-load-error")).toBeInTheDocument();
  });

  it("marks the surface when the cart is empty", () => {
    storeState.loading = false;
    storeState.cart = emptyCart;

    renderInIntl(<CartPageView locale="en" labels={labels} />);

    expect(screen.getByTestId("cart-page")).toBeInTheDocument();
    expect(screen.getByTestId("cart-empty-state")).toBeInTheDocument();
  });

  it("keeps showing an empty cart as empty while it is read again", () => {
    storeState.loading = true;
    storeState.cart = emptyCart;

    renderInIntl(<CartPageView locale="en" labels={labels} />);

    expect(screen.getByTestId("cart-empty-state")).toBeInTheDocument();
    // The automatic speed check looks for this list to know the page has its content.
    expect(screen.getByTestId("cart-empty-trust-list")).toBeInTheDocument();
    expect(screen.queryByTestId("cart-order-summary")).not.toBeInTheDocument();
    expect(screen.queryByTestId("cart-sticky-bar")).not.toBeInTheDocument();
  });

  it("marks the surface when the cart is populated (the Run #68 failure case)", () => {
    storeState.loading = false;
    storeState.cart = populatedCart;

    renderInIntl(<CartPageView locale="en" labels={labels} />);

    expect(screen.getByTestId("cart-page")).toBeInTheDocument();
    // The exact surfaces Run #68's screenshots proved were rendering fine while
    // `cart-page` was missing — so this asserts the contract, not the feature.
    expect(screen.getByTestId("cart-order-summary")).toBeInTheDocument();
    expect(screen.getByTestId("cart-subtotal")).toBeInTheDocument();
    expect(screen.getByTestId("cart-checkout-cta")).toBeInTheDocument();
  });

  it("explains why checkout sent the buyer back when their stock hold lapsed", () => {
    storeState.loading = false;
    storeState.cart = populatedCart;
    searchQuery = "notice=reservation_expired";

    renderInIntl(<CartPageView locale="en" labels={labels} />);

    expect(screen.getByTestId("cart-reservation-expired-notice")).toHaveTextContent(
      labels.reservationExpiredNotice,
    );
    expect(screen.queryByTestId("cart-stock-unavailable-notice")).not.toBeInTheDocument();
  });

  it("shows no checkout notice on an ordinary cart visit", () => {
    storeState.loading = false;
    storeState.cart = populatedCart;

    renderInIntl(<CartPageView locale="en" labels={labels} />);

    expect(screen.queryByTestId("cart-reservation-expired-notice")).not.toBeInTheDocument();
  });

  it("keeps exactly one cart-page marker per render", () => {
    storeState.loading = false;
    storeState.cart = populatedCart;

    renderInIntl(<CartPageView locale="en" labels={labels} />);

    expect(screen.getAllByTestId("cart-page")).toHaveLength(1);
  });
});

describe("cart order summary vs the floating Ask button", () => {
  let observers: ObservedIntersection[] = [];

  beforeEach(() => {
    observers = [];
    installStrictIntersectionObserverStub(observers);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    delete document.documentElement.dataset.cartSummaryView;
  });

  it("flags the root while the full order summary is on screen and clears it after", () => {
    storeState.loading = false;
    storeState.cart = populatedCart;

    renderInIntl(<CartPageView locale="en" labels={labels} />);
    const askObserver = observers.find((o) => o.options === undefined)?.callback;
    expect(askObserver).toBeDefined();
    expect(document.documentElement.dataset.cartSummaryView).toBeUndefined();

    act(() => askObserver?.([{ isIntersecting: true }]));
    expect(document.documentElement.dataset.cartSummaryView).toBe("on");

    act(() => askObserver?.([{ isIntersecting: false }]));
    expect(document.documentElement.dataset.cartSummaryView).toBeUndefined();
  });

  it("clears the flag when the cart page unmounts", () => {
    storeState.loading = false;
    storeState.cart = populatedCart;

    const view = renderInIntl(<CartPageView locale="en" labels={labels} />);
    const askObserver = observers.find((o) => o.options === undefined)?.callback;
    act(() => askObserver?.([{ isIntersecting: true }]));
    expect(document.documentElement.dataset.cartSummaryView).toBe("on");

    view.unmount();
    expect(document.documentElement.dataset.cartSummaryView).toBeUndefined();
  });
});

describe("cart sticky bar visibility (360×640 / 360×740)", () => {
  let observers: ObservedIntersection[] = [];

  beforeEach(() => {
    observers = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({
          free_delivery_threshold_ngwee: 50_000,
          pilot_max_order_ngwee: null,
        }),
      ),
    );
    installStrictIntersectionObserverStub(observers);
    storeState.loading = false;
    storeState.cart = populatedCart;
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  function checkoutObserver() {
    return observers.find((o) => o.options?.rootMargin === "0px 0px -56px 0px")?.callback;
  }

  function deliveryObserver() {
    return observers.find((o) => o.options?.rootMargin === "0px 0px -136px 0px")?.callback;
  }

  it("rejects calc()/var() rootMargin like a real browser", () => {
    expect(() => assertRootMarginPxOrPercent("0px 0px calc(-3.5rem - var(--x)) 0px")).toThrow(
      /px or %/,
    );
    expect(
      () => new IntersectionObserver(() => {}, { rootMargin: "0px 0px -136px 0px" }),
    ).not.toThrow();
  });

  it("renders a populated cart without throwing on observer setup", () => {
    expect(() => renderInIntl(<CartPageView locale="en" labels={labels} />)).not.toThrow();
  });

  it("registers 0.99 on the checkout CTA observer for almost-full visibility (#2232)", () => {
    renderInIntl(<CartPageView locale="en" labels={labels} />);
    const checkout = observers.find((o) => o.options?.rootMargin === "0px 0px -56px 0px");
    expect(checkout?.options?.threshold).toEqual(expect.arrayContaining([0.99]));
  });

  it("leaves cart-subtotal visible on phones without max-lg:hidden (shop-checkout-momo)", () => {
    renderInIntl(<CartPageView locale="en" labels={labels} />);
    expect(screen.getByTestId("cart-mobile-summary-checkout").className).not.toContain(
      "max-lg:hidden",
    );
    expect(screen.getByTestId("cart-subtotal")).toBeVisible();
  });

  it("at 360×640 uses invisible on the sticky bar while the summary CTA is pinned", () => {
    Object.defineProperty(window, "innerHeight", { configurable: true, value: 640 });
    renderInIntl(<CartPageView locale="en" labels={labels} />);
    act(() =>
      deliveryObserver()?.([
        {
          isIntersecting: true,
          intersectionRatio: 1,
          boundingClientRect: { bottom: 500 },
          rootBounds: { bottom: 504 },
        },
      ]),
    );
    const sticky = screen.getByTestId("cart-sticky-bar");
    act(() => checkoutObserver()?.([{ isIntersecting: true, intersectionRatio: 0.99 }]));
    expect(sticky.className).toContain("invisible");
    expect(sticky.className).not.toContain(" hidden");
    expect(screen.getByTestId("cart-checkout-cta")).toBeInTheDocument();
  });

  it("at 360×740 keeps the sticky bar active until the delivery notice clears", () => {
    Object.defineProperty(window, "innerHeight", { configurable: true, value: 740 });
    renderInIntl(<CartPageView locale="en" labels={labels} />);
    const sticky = screen.getByTestId("cart-sticky-bar");
    act(() =>
      deliveryObserver()?.([
        {
          isIntersecting: true,
          intersectionRatio: 0.5,
          boundingClientRect: { bottom: 620 },
          rootBounds: { bottom: 604 },
        },
      ]),
    );
    expect(sticky.className).toContain("invisible");
    act(() =>
      deliveryObserver()?.([
        {
          isIntersecting: true,
          intersectionRatio: 1,
          boundingClientRect: { bottom: 580 },
          rootBounds: { bottom: 604 },
        },
      ]),
    );
    expect(sticky).toHaveAttribute("data-cart-sticky-active", "true");
  });
});
