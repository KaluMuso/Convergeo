// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";

import { PaymentFailed } from "./payment-failed";
import { PendingPaymentShell, UssdWait } from "./ussd-wait";

import type { PaymentStatusPayload, PendingLabels } from "./ussd-wait";

const ussdLabels = {
  title: checkoutMessages.checkout.ussd.title,
  subtitle: checkoutMessages.checkout.ussd.subtitle,
  amountLabel: checkoutMessages.checkout.ussd.amountLabel,
  mtnHelp: checkoutMessages.checkout.ussd.mtnHelp,
  airtelHelp: checkoutMessages.checkout.ussd.airtelHelp,
  genericHelp: checkoutMessages.checkout.ussd.genericHelp,
  waiting: checkoutMessages.checkout.ussd.waiting,
  doNotClose: checkoutMessages.checkout.ussd.doNotClose,
  pollAria: checkoutMessages.checkout.pending.pollAria,
};

const failedLabels = {
  timeoutTitle: checkoutMessages.checkout.pending.timeoutTitle,
  timeoutBody: checkoutMessages.checkout.pending.timeoutBody,
  retry: checkoutMessages.checkout.pending.retry,
  retrying: checkoutMessages.checkout.pending.retrying,
  retryError: checkoutMessages.checkout.pending.retryError,
  cancelledTitle: checkoutMessages.checkout.pending.cancelledTitle,
  cancelledBody: checkoutMessages.checkout.pending.cancelledBody,
  cancelledCta: checkoutMessages.checkout.pending.cancelledCta,
};

/**
 * PendingPaymentShell harness.
 *
 * Only the shell's three real boundaries are replaced — the Supabase session,
 * the API client and the Next router. Everything else (formatK, the labels,
 * resolveMomoPollOutcome, the rendered surfaces) is the production code.
 *
 * `next/navigation` is mocked through nested closures so the factory, which
 * vi.mock hoists above these declarations, never reads them at module-load
 * time — only when the component actually renders.
 */
const routerReplace = vi.fn<(href: string) => void>();
const routerPush = vi.fn<(href: string) => void>();
const apiRequest = vi.fn<(endpoint: string) => Promise<unknown>>();

/**
 * Recorded SYNCHRONOUSLY, inside router.replace itself.
 *
 * This is the ordering evidence: if the redirect is issued from the polling
 * callback (the S2 behaviour) the confirming node has not been committed yet
 * and this reads false; if it is issued from an effect that runs after the
 * commit, the node is already in the DOM and it reads true.
 */
const redirect = {
  confirmingInDomAtFirstReplace: null as boolean | null,
  targets: [] as string[],
};

vi.mock("../../../../../lib/customer-session", () => ({
  useSession: () => ({
    session: { access_token: "test-access-token" },
    loading: false,
  }),
}));

vi.mock("next/navigation", () => {
  // ONE stable router instance, like Next's own useRouter. A fresh object per
  // render would change the identity of every effect dependency that holds the
  // router and re-run those effects — a mock artefact that would mask, not
  // expose, the ordering defect under test.
  const router = {
    replace: (href: string) => {
      if (redirect.confirmingInDomAtFirstReplace === null) {
        redirect.confirmingInDomAtFirstReplace =
          document.querySelector('[data-testid="payment-confirming"]') !== null;
      }
      redirect.targets.push(href);
      routerReplace(href);
    },
    push: (href: string) => routerPush(href),
    refresh: () => {},
  };
  return { useRouter: () => router };
});

// Only createApiClient is replaced — the real ApiError class is kept so the
// shell's `instanceof ApiError` branches stay meaningful.
vi.mock("@vergeo/config", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@vergeo/config")>();
  return {
    ...actual,
    createApiClient: () => ({
      request: (endpoint: string) => apiRequest(endpoint),
    }),
  };
});

vi.mock("../../../../../lib/api-base-url", () => ({
  resolveApiBaseUrl: () => "https://api.test.invalid",
  getApiBaseUrl: () => "https://api.test.invalid",
}));

const pendingMessages = checkoutMessages.checkout.pending;

const pendingLabels: PendingLabels = {
  pageTitle: pendingMessages.pageTitle,
  neutralTitle: pendingMessages.neutralTitle,
  loading: pendingMessages.loading,
  error: pendingMessages.error,
  pollAria: pendingMessages.pollAria,
  successRedirect: pendingMessages.successRedirect,
  confirmingTitle: pendingMessages.confirmingTitle,
  confirmingBody: pendingMessages.confirmingBody,
  codTitle: pendingMessages.codTitle,
  codBody: pendingMessages.codBody,
  codCta: pendingMessages.codCta,
  youSaved: pendingMessages.youSaved,
  viewOrder: pendingMessages.viewOrder,
  ticketUnavailableBody: pendingMessages.ticketUnavailableBody,
  ussd: ussdLabels,
  failed: failedLabels,
  codConfirmation: {
    ...pendingMessages.cod,
    trustLine: "You pay on delivery → We deliver → You confirm",
  },
};

function statusPayload(overrides: Partial<PaymentStatusPayload> = {}): PaymentStatusPayload {
  return {
    checkout_group_id: "chk-e2e-1",
    payment_id: "pay-1",
    status: "ussd_pushed",
    amount_ngwee: 25_000,
    rail: "mtn",
    cod: false,
    order_id: "order-9",
    payer_phone: "+260970000001",
    ...overrides,
  };
}

/** Render the shell with `GET /payments/status` answering with `payload`. */
function renderPendingShell(
  payload: PaymentStatusPayload,
  ticketCheckout = false,
  labels: PendingLabels = pendingLabels,
) {
  redirect.confirmingInDomAtFirstReplace = null;
  redirect.targets = [];
  apiRequest.mockImplementation(async (endpoint: string) => {
    if (endpoint.startsWith("/payments/status")) {
      return payload;
    }
    if (endpoint.startsWith("/account/orders/")) {
      return { discount_ngwee: 0 };
    }
    throw new Error(`unexpected endpoint in this test: ${endpoint}`);
  });

  render(
    <PendingPaymentShell
      locale="en"
      groupId="chk-e2e-1"
      labels={labels}
      ticketCheckout={ticketCheckout}
    />,
  );
  return { replace: routerReplace, redirect };
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("UssdWait", () => {
  it("renders waiting state with formatted amount", () => {
    render(<UssdWait locale="en" amountNgwee={25_000} rail="mtn" labels={ussdLabels} />);

    expect(screen.getByTestId("ussd-wait")).toBeInTheDocument();
    expect(screen.getByText(checkoutMessages.checkout.ussd.title)).toBeInTheDocument();
    expect(screen.getByText("K250.00")).toBeInTheDocument();
    expect(
      screen.getByText(checkoutMessages.checkout.ussd.mtnHelp.replace("{amount}", "K250.00")),
    ).toBeInTheDocument();
  });
});

describe("PaymentFailed state transitions", () => {
  it("renders expired/failed retry UI", async () => {
    const user = userEvent.setup();
    const onRetry = vi.fn();

    render(
      <PaymentFailed
        locale="en"
        amountNgwee={25_000}
        variant="expired"
        labels={failedLabels}
        onRetry={onRetry}
      />,
    );

    expect(screen.getByTestId("payment-expired")).toBeInTheDocument();
    const retryButton = screen.getByTestId("payment-retry-button");
    await user.click(retryButton);
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("renders cancelled guidance", () => {
    render(
      <PaymentFailed
        locale="en"
        amountNgwee={25_000}
        variant="cancelled"
        labels={failedLabels}
        onBackToCheckout={vi.fn()}
      />,
    );

    expect(screen.getByTestId("payment-cancelled")).toBeInTheDocument();
    expect(screen.getByText(checkoutMessages.checkout.pending.cancelledTitle)).toBeInTheDocument();
  });

  it("shows retry error message", () => {
    render(
      <PaymentFailed
        locale="en"
        amountNgwee={25_000}
        variant="failed"
        labels={failedLabels}
        errorMessage={failedLabels.retryError}
        onRetry={vi.fn()}
      />,
    );

    expect(screen.getByTestId("payment-failed-error")).toHaveTextContent(failedLabels.retryError);
  });
});

/**
 * Payment-confirming commit ordering (S2 regression).
 *
 * `PendingPaymentShell` used to call `setStatusPayload(payload)` and
 * `router.replace(orderRoute)` back to back inside the polling callback, so
 * navigation could begin before React committed the state that renders the
 * honest `payment-confirming` surface — the buyer, and the E2E certification,
 * could be moved off the pending page without that surface ever existing.
 *
 * The evidence is `redirect.confirmingInDomAtFirstReplace`, sampled inside
 * router.replace itself: it answers "was the confirming surface already in the
 * document when navigation was issued?". Against the S2 single-effect version
 * that is false; the split effect makes it true by construction, with no
 * sleep, timer or artificial delay.
 */
describe("PendingPaymentShell — provider success commits payment-confirming before redirect", () => {
  it("renders payment-confirming, claims nothing paid, and only then redirects", async () => {
    const { replace, redirect: observed } = renderPendingShell(
      statusPayload({ status: "success" }),
    );

    // The honest confirming surface exists.
    const confirming = await screen.findByTestId("payment-confirming");
    expect(confirming).toBeInTheDocument();
    expect(screen.getByText(pendingMessages.confirmingTitle)).toBeInTheDocument();

    // It is NOT a final-paid representation.
    expect(screen.queryByTestId("payment-success")).toBeNull();
    expect(screen.queryByTestId("payment-card-success")).toBeNull();
    expect(screen.queryByTestId("payment-cod")).toBeNull();
    expect(screen.queryByText(/you paid|paid upfront|payment complete|paid in full/i)).toBeNull();

    // The authoritative order redirect still happens…
    await waitFor(() => {
      expect(replace).toHaveBeenCalledWith("/en/account/orders/order-9");
    });
    expect(replace).toHaveBeenCalledTimes(1);

    // …and the confirming surface was committed BEFORE it was issued. This is
    // the assertion the S2 implementation cannot satisfy.
    expect(observed.confirmingInDomAtFirstReplace).toBe(true);
  });

  it("falls back to the order list when the payload carries no order id", async () => {
    const { replace, redirect: observed } = renderPendingShell(
      statusPayload({ status: "success", order_id: "" }),
    );

    await screen.findByTestId("payment-confirming");
    await waitFor(() => {
      expect(replace).toHaveBeenCalledWith("/en/account/orders");
    });
    expect(observed.confirmingInDomAtFirstReplace).toBe(true);
  });

  it("does not redirect while the provider is still pushing — ussd-wait holds", async () => {
    const { replace } = renderPendingShell(statusPayload({ status: "ussd_pushed" }));

    await screen.findByTestId("ussd-wait");
    expect(screen.queryByTestId("payment-confirming")).toBeNull();
    expect(replace).not.toHaveBeenCalled();
  });

  it("keeps COD on its own honest surface — never the confirming one", async () => {
    const { replace } = renderPendingShell(statusPayload({ status: "pending", cod: true }));

    await screen.findByTestId("payment-cod");
    expect(screen.queryByTestId("payment-confirming")).toBeNull();
    // UX pass 4: COD stays on its confirmation (no auto-redirect) so the buyer
    // can read the order number and next steps.
    expect(replace).not.toHaveBeenCalled();
  });

  it("a cash order never shows the pay-on-your-phone title, even while loading", async () => {
    renderPendingShell(statusPayload({ status: "pending", cod: true }));
    // Loading state: neutral heading, not the phone-payment one.
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      pendingMessages.neutralTitle,
    );
    expect(screen.queryByText(pendingMessages.pageTitle)).toBeNull();
    await screen.findByTestId("payment-cod");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(pendingMessages.codTitle);
    expect(screen.queryByText(pendingMessages.pageTitle)).toBeNull();
  });

  it("COD confirmation shows the order number, amount due and what happens next", async () => {
    const { replace } = renderPendingShell(
      statusPayload({
        status: "pending",
        cod: true,
        order_id: "a1b2c3d4-0000-0000-0000-000000000000",
      }),
    );

    await screen.findByTestId("payment-cod");
    expect(screen.getByTestId("payment-cod-order-number")).toHaveTextContent("A1B2C3D4");
    expect(screen.getByTestId("payment-cod-trust")).toHaveTextContent(
      "You pay on delivery → We deliver → You confirm",
    );
    const steps = screen.getByTestId("payment-cod-next-steps");
    expect(steps).toHaveTextContent(pendingMessages.cod.step1Title);
    expect(steps).toHaveTextContent(pendingMessages.cod.step2Title);
    expect(steps).toHaveTextContent(pendingMessages.cod.step3Body.replace("{amount}", "K250.00"));
    expect(screen.getByRole("link", { name: pendingMessages.cod.contactCta })).toHaveAttribute(
      "href",
      "/en/contact",
    );
    // Honesty: COD never claims an online payment happened.
    expect(screen.queryByText(/you paid|held by/i)).toBeNull();
    await new Promise((resolve) => setTimeout(resolve, 2700));
    expect(replace).not.toHaveBeenCalled();
  });

  it("COD confirmation shows You saved when the order response carries discount_ngwee", async () => {
    apiRequest.mockImplementation(async (endpoint: string) => {
      if (endpoint.startsWith("/payments/status")) {
        return statusPayload({
          status: "pending",
          cod: true,
          order_id: "a1b2c3d4-0000-0000-0000-000000000000",
        });
      }
      if (endpoint.startsWith("/account/orders/")) {
        return { discount_ngwee: 5_000 };
      }
      throw new Error(`unexpected endpoint: ${endpoint}`);
    });

    render(<PendingPaymentShell locale="en" groupId="chk-e2e-1" labels={pendingLabels} />);

    await screen.findByTestId("payment-cod");
    await waitFor(() => {
      expect(screen.getByTestId("order-confirmation-you-saved")).toHaveTextContent(
        "You saved K50.00",
      );
    });
  });

  it("a failed payment neither confirms nor redirects", async () => {
    const { replace } = renderPendingShell(statusPayload({ status: "failed" }));

    await screen.findByTestId("payment-failed");
    expect(screen.queryByTestId("payment-confirming")).toBeNull();
    expect(replace).not.toHaveBeenCalled();
  });

  it("shows an honest ticket cancellation with an order link, preserving product checkout behavior", async () => {
    const user = userEvent.setup();
    renderPendingShell(statusPayload({ status: "cancelled" }), true);
    expect(await screen.findByTestId("ticket-payment-unavailable")).toHaveTextContent(
      pendingMessages.ticketUnavailableBody,
    );
    expect(screen.getByRole("link", { name: pendingMessages.viewOrder })).toHaveAttribute(
      "href",
      "/en/account/orders/order-9",
    );
    expect(routerPush).not.toHaveBeenCalled();

    cleanup();
    routerPush.mockClear();
    renderPendingShell(statusPayload({ status: "cancelled" }));
    await user.click(await screen.findByRole("button", { name: failedLabels.cancelledCta }));
    expect(routerPush).toHaveBeenCalledWith("/en/checkout");
  });

  it("sends a kept order to the To pay list, never back to the cart", async () => {
    const user = userEvent.setup();
    renderPendingShell(statusPayload({ status: "cancelled", order_kept: true }));
    await user.click(await screen.findByRole("button", { name: failedLabels.cancelledCta }));
    expect(routerPush).toHaveBeenCalledTimes(1);
    expect(routerPush).toHaveBeenCalledWith("/en/account/orders/to-pay");
  });

  it.each([
    [true, "/en/account/orders/to-pay"],
    [false, "/en/cart"],
    [undefined, "/en/cart"],
  ])("after Cancel and try again with order_kept=%s the buyer goes to %s", async (kept, path) => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const { noPromptTitle, noPromptCancel } = checkoutMessages.checkout.ussd;
      renderPendingShell(statusPayload({ status: "ussd_pushed" }), false, {
        ...pendingLabels,
        ussd: { ...pendingLabels.ussd, noPromptTitle, noPromptCancel },
      });
      const waiting = apiRequest.getMockImplementation();
      apiRequest.mockImplementation(async (...args: unknown[]) =>
        args[0] === "/payments/cancel-attempt"
          ? { checkout_group_id: "chk-e2e-1", result: "cancelled", order_kept: kept }
          : (waiting as (...a: unknown[]) => unknown)(...args),
      );
      await screen.findByText(pendingLabels.ussd.title);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(95_000);
      });
      await act(async () => {
        screen.getByTestId("ussd-cancel").click();
      });
      expect(routerPush).toHaveBeenCalledWith(path);
    } finally {
      vi.useRealTimers();
    }
  });

  it("does not promise a retry for an expired ticket attempt", async () => {
    renderPendingShell(statusPayload({ status: "expired" }), true);
    expect(await screen.findByTestId("ticket-payment-unavailable")).toHaveTextContent(
      pendingMessages.ticketUnavailableBody,
    );
    expect(screen.queryByTestId("payment-retry-button")).not.toBeInTheDocument();
  });
});

describe("PendingPaymentShell group routes (paid ticket / service deposit)", () => {
  const groupRoutes = {
    success: "/en/account/tickets",
    checkout: "/en/checkout?group=chk-e2e-1",
  };

  function renderGroupShell(payload: PaymentStatusPayload) {
    redirect.confirmingInDomAtFirstReplace = null;
    redirect.targets = [];
    apiRequest.mockImplementation(async () => payload);
    render(
      <PendingPaymentShell
        locale="en"
        groupId="chk-e2e-1"
        labels={pendingLabels}
        groupRoutes={groupRoutes}
      />,
    );
  }

  it("lands a confirmed ticket payment in the ticket wallet, not the order page", async () => {
    renderGroupShell(statusPayload({ status: "success" }));
    await waitFor(() => expect(routerReplace).toHaveBeenCalledWith("/en/account/tickets"));
    expect(redirect.targets).not.toContain("/en/account/orders/order-9");
  });

  it("sends a cancelled group payment back to the group checkout, not the cart", async () => {
    const user = userEvent.setup();
    renderGroupShell(statusPayload({ status: "cancelled" }));
    await user.click(
      await screen.findByRole("button", {
        name: checkoutMessages.checkout.pending.cancelledCta,
      }),
    );
    expect(routerPush).toHaveBeenCalledWith("/en/checkout?group=chk-e2e-1");
  });
});

describe("UssdWait no-prompt notice", () => {
  const noPromptLabels = {
    ...ussdLabels,
    noPromptTitle: checkoutMessages.checkout.ussd.noPromptTitle,
    noPromptBody: checkoutMessages.checkout.ussd.noPromptBody,
    noPromptCheck: checkoutMessages.checkout.ussd.noPromptCheck,
    networkMtn: "MTN",
    networkAirtel: "Airtel",
  };

  it("stays quiet at first and tells the buyer after the wait with the number and network", async () => {
    vi.useFakeTimers();
    const onCheckNow = vi.fn();
    render(
      <UssdWait
        locale="en"
        amountNgwee={800}
        rail="mtn"
        labels={noPromptLabels}
        payerPhone="+260971715270"
        onCheckNow={onCheckNow}
        noPromptAfterMs={60_000}
      />,
    );
    expect(screen.queryByTestId("ussd-no-prompt")).not.toBeInTheDocument();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(59_000);
    });
    expect(screen.queryByTestId("ussd-no-prompt")).not.toBeInTheDocument();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2_000);
    });
    const notice = screen.getByTestId("ussd-no-prompt");
    expect(notice).toHaveTextContent(noPromptLabels.noPromptTitle);
    expect(notice).toHaveTextContent("+260971715270");
    expect(notice).toHaveTextContent("MTN");

    screen.getByTestId("ussd-check-now").click();
    expect(onCheckNow).toHaveBeenCalledTimes(1);
    vi.useRealTimers();
  });

  it("offers Cancel and try again after the wait and shows when payment is already collected", async () => {
    vi.useFakeTimers();
    const onCancel = vi
      .fn<() => Promise<"collected" | "failed" | null>>()
      .mockResolvedValue("collected");
    render(
      <UssdWait
        locale="en"
        amountNgwee={800}
        rail="airtel"
        labels={{
          ...noPromptLabels,
          noPromptCancel: checkoutMessages.checkout.ussd.noPromptCancel,
          noPromptCancelError: checkoutMessages.checkout.ussd.noPromptCancelError,
          noPromptCollected: checkoutMessages.checkout.ussd.noPromptCollected,
        }}
        payerPhone="+260971715270"
        onCancel={onCancel}
        noPromptAfterMs={60_000}
      />,
    );
    expect(screen.queryByTestId("ussd-cancel")).not.toBeInTheDocument();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(61_000);
    });
    await act(async () => {
      screen.getByTestId("ussd-cancel").click();
    });

    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("ussd-cancel-error")).toHaveTextContent(
      checkoutMessages.checkout.ussd.noPromptCollected,
    );
    vi.useRealTimers();
  });
});
