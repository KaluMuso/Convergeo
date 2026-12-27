// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";

/**
 * Issue #1653: a failed cart load (network / 5xx / hang) must show an error with
 * Retry, never the empty-cart state. These run the REAL store and refresh path
 * against a stubbed fetch, so a regression in the data hook is caught too.
 */

vi.mock("@vergeo/auth/browser-client-lazy", () => ({
  getBrowserClient: async () => ({
    auth: { getSession: async () => ({ data: { session: null } }) },
  }),
}));
vi.mock("../../../../../lib/api-base-url", () => ({
  getApiBaseUrl: () => "https://api.example.test",
}));
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(""),
}));

// The page enables the identity barrier; settle it as a signed-out guest so the
// real cart read path (not the auth handshake) is what these tests exercise.
vi.mock("../../../../../lib/customer-session", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../../../../lib/customer-session")>();
  return {
    ...actual,
    initializeCustomerSession: vi.fn(() => Promise.resolve()),
    getReadyCustomerSession: vi.fn(async () => null),
    customerAuth: {
      ...actual.customerAuth,
      subscribe: () => () => undefined,
      snapshot: () => ({ session: null, loading: false, error: null, generation: 0 }),
    },
  };
});

import {
  CART_READ_TIMEOUT_MS,
  refreshCart,
  resetCartClientForTests,
  setStoreStateForTests,
  type CartResponse,
} from "./mini-cart-drawer";

const { CartPageView } = await import("./vendor-groups");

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

const emptyCart: CartResponse = {
  cart_id: "cart-1",
  items: [],
  vendor_groups: [],
  subtotal_ngwee: 0,
  conflicts: [],
  notices: [],
};

function json(value: unknown, status = 200): Response {
  return new Response(JSON.stringify(value), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function stubFetch(handler: (path: string, init?: RequestInit) => Promise<Response>) {
  const fn = vi.fn((input: RequestInfo | URL, init?: RequestInit) =>
    handler(new URL(String(input)).pathname, init),
  );
  vi.stubGlobal("fetch", fn);
  return fn;
}

const cartGets = (fn: ReturnType<typeof stubFetch>) => {
  return fn.mock.calls.filter(([url]) => new URL(String(url)).pathname === "/cart").length;
};

beforeEach(() => {
  resetCartClientForTests();
  setStoreStateForTests({
    cart: null,
    notices: [],
    loading: true,
    loadError: false,
  });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("cart load failure (#1653)", () => {
  it("shows the error state with Retry, not the empty cart, when GET /cart returns 500", async () => {
    stubFetch(async () => json({ error: { code: "server_error", message: "boom" } }, 500));
    renderInIntl(<CartPageView locale="en" labels={labels} />);
    await act(async () => {
      await refreshCart();
    });

    expect(await screen.findByTestId("cart-load-error")).toBeInTheDocument();
    expect(screen.getByTestId("cart-load-error-retry")).toBeInTheDocument();
    expect(screen.queryByTestId("cart-empty-state")).not.toBeInTheDocument();
  });

  it("shows the error state when the network request rejects", async () => {
    stubFetch(async () => {
      throw new TypeError("Failed to fetch");
    });
    renderInIntl(<CartPageView locale="en" labels={labels} />);
    await act(async () => {
      await refreshCart();
    });

    expect(await screen.findByTestId("cart-load-error")).toBeInTheDocument();
    expect(screen.queryByTestId("cart-empty-state")).not.toBeInTheDocument();
  });

  it("turns a hung GET /cart into the error state once the read timeout elapses", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const fn = stubFetch(
      (_path, init) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () =>
            reject(new DOMException("Timed out", "TimeoutError")),
          );
        }),
    );
    // AbortSignal.timeout uses an internal timer that fake timers do not drive,
    // so back it with a controller we can fire on the fake clock.
    const timeoutSpy = vi.spyOn(AbortSignal, "timeout").mockImplementation((ms: number) => {
      const controller = new AbortController();
      setTimeout(() => controller.abort(), ms);
      return controller.signal;
    });

    renderInIntl(<CartPageView locale="en" labels={labels} />);
    let pending!: Promise<unknown>;
    await act(async () => {
      pending = refreshCart();
    });
    expect(screen.getByTestId("cart-loading")).toBeInTheDocument();
    expect(timeoutSpy).toHaveBeenCalledWith(CART_READ_TIMEOUT_MS);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(CART_READ_TIMEOUT_MS + 1);
      await pending;
    });

    expect(cartGets(fn)).toBe(1);
    expect(screen.getByTestId("cart-load-error")).toBeInTheDocument();
    expect(screen.queryByTestId("cart-empty-state")).not.toBeInTheDocument();
    timeoutSpy.mockRestore();
  });

  it("Retry refetches the cart and shows the empty state only once it really is empty", async () => {
    // Down until Retry is pressed, not "down for the first call": the page may
    // read the cart on its own before this test asks it to.
    let serverUp = false;
    const fn = stubFetch(async (path) => {
      if (path === "/cart/revalidate") return json({ notices: [] });
      return serverUp
        ? json(emptyCart)
        : json({ error: { code: "server_error", message: "boom" } }, 503);
    });
    renderInIntl(<CartPageView locale="en" labels={labels} />);
    await act(async () => {
      await refreshCart();
    });
    expect(await screen.findByTestId("cart-load-error")).toBeInTheDocument();
    const readsBefore = cartGets(fn);

    serverUp = true;
    await userEvent.click(screen.getByTestId("cart-load-error-retry"));

    await waitFor(() => expect(screen.getByTestId("cart-empty-state")).toBeInTheDocument());
    expect(cartGets(fn)).toBe(readsBefore + 1);
    expect(screen.queryByTestId("cart-load-error")).not.toBeInTheDocument();
  });

  it("a genuinely empty cart shows the empty state and no error", async () => {
    stubFetch(async (path) =>
      path === "/cart/revalidate" ? json({ notices: [] }) : json(emptyCart),
    );
    renderInIntl(<CartPageView locale="en" labels={labels} />);
    await act(async () => {
      await refreshCart();
    });

    expect(await screen.findByTestId("cart-empty-state")).toBeInTheDocument();
    expect(screen.queryByTestId("cart-load-error")).not.toBeInTheDocument();
  });
});
