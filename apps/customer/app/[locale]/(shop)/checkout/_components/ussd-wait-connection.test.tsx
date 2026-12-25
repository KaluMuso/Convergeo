// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ApiError } from "@vergeo/config";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";

import { PendingPaymentShell } from "./ussd-wait";

import type { PaymentStatusPayload, PendingLabels } from "./ussd-wait";

const routerReplace = vi.fn<(href: string) => void>();
const apiRequest = vi.fn<(endpoint: string, init?: { method?: string }) => Promise<unknown>>();

vi.mock("../../../../../lib/customer-session", () => ({
  useSession: () => ({
    session: { access_token: "test-access-token" },
    loading: false,
  }),
}));

vi.mock("next/navigation", () => {
  const router = {
    replace: (href: string) => routerReplace(href),
    push: () => {},
    refresh: () => {},
  };
  return { useRouter: () => router };
});

vi.mock("@vergeo/config", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@vergeo/config")>();
  return {
    ...actual,
    createApiClient: () => ({
      request: (endpoint: string, init?: { method?: string }) => apiRequest(endpoint, init),
    }),
  };
});

vi.mock("../../../../../lib/api-base-url", () => ({
  resolveApiBaseUrl: () => "https://api.test.invalid",
  getApiBaseUrl: () => "https://api.test.invalid",
}));

const pending = checkoutMessages.checkout.pending;
const ussd = checkoutMessages.checkout.ussd;

const labels: PendingLabels = {
  pageTitle: pending.pageTitle,
  neutralTitle: pending.neutralTitle,
  loading: pending.loading,
  error: pending.error,
  pollAria: pending.pollAria,
  successRedirect: pending.successRedirect,
  confirmingTitle: pending.confirmingTitle,
  confirmingBody: pending.confirmingBody,
  codTitle: pending.codTitle,
  codBody: pending.codBody,
  codCta: pending.codCta,
  youSaved: pending.youSaved,
  viewOrder: pending.viewOrder,
  ticketUnavailableBody: pending.ticketUnavailableBody,
  ussd: {
    title: ussd.title,
    subtitle: ussd.subtitle,
    amountLabel: ussd.amountLabel,
    mtnHelp: ussd.mtnHelp,
    airtelHelp: ussd.airtelHelp,
    genericHelp: ussd.genericHelp,
    waiting: ussd.waiting,
    doNotClose: ussd.doNotClose,
    pollAria: pending.pollAria,
    noPromptCheck: ussd.noPromptCheck,
  },
  failed: {
    timeoutTitle: pending.timeoutTitle,
    timeoutBody: pending.timeoutBody,
    retry: pending.retry,
    retrying: pending.retrying,
    retryError: pending.retryError,
    cancelledTitle: pending.cancelledTitle,
    cancelledBody: pending.cancelledBody,
    cancelledCta: pending.cancelledCta,
  },
};

const waiting: PaymentStatusPayload = {
  checkout_group_id: "chk-1",
  payment_id: "pay-1",
  status: "ussd_pushed",
  amount_ngwee: 25_000,
  rail: "mtn",
  cod: false,
  order_id: "order-9",
  payer_phone: "+260970000001",
};
const approved: PaymentStatusPayload = { ...waiting, status: "success" };

const offline = () => new ApiError("network_error", "Network request failed", { status: 0 });

function statusReads() {
  return apiRequest.mock.calls.filter(([endpoint]) => endpoint.startsWith("/payments/status"));
}

/** Every call the page made must be a read of the payment status: never a retry, never a write. */
function expectOnlyStatusReads() {
  for (const [endpoint, init] of apiRequest.mock.calls) {
    expect(endpoint.startsWith("/payments/status")).toBe(true);
    expect(init?.method ?? "GET").toBe("GET");
  }
}

async function flush(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

function mount() {
  render(<PendingPaymentShell locale="en" groupId="chk-1" labels={labels} />);
}

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.clearAllMocks();
  apiRequest.mockReset();
});

describe("PendingPaymentShell — connection drops while waiting for the PIN", () => {
  it("keeps the wait screen, says the connection is a problem, and keeps checking by itself", async () => {
    apiRequest
      .mockResolvedValueOnce(waiting)
      .mockRejectedValueOnce(offline())
      .mockRejectedValueOnce(offline())
      .mockResolvedValue(approved);
    mount();
    await flush(0);
    expect(screen.getByTestId("ussd-wait")).toBeInTheDocument();

    await flush(2000);
    expect(screen.getByTestId("payment-connection-lost")).toHaveTextContent(pending.error);
    expect(screen.getByTestId("ussd-wait")).toBeInTheDocument();
    expect(screen.getByTestId("payment-check-again")).toHaveTextContent(ussd.noPromptCheck);
    expect(screen.queryByTestId("payment-status-error")).not.toBeInTheDocument();

    // Still offline on the next read, then the connection is back: late approval is picked up.
    await flush(4000);
    expect(screen.getByTestId("payment-connection-lost")).toBeInTheDocument();
    await flush(8000);
    expect(screen.getByTestId("payment-confirming")).toBeInTheDocument();
    expect(routerReplace).toHaveBeenCalledWith("/en/account/orders/order-9");
    expect(screen.queryByTestId("payment-connection-lost")).not.toBeInTheDocument();
    expectOnlyStatusReads();
  });

  it("Check again reads the status right now and clears the notice when it works", async () => {
    apiRequest
      .mockResolvedValueOnce(waiting)
      .mockRejectedValueOnce(offline())
      .mockResolvedValue(waiting);
    mount();
    await flush(0);
    await flush(2000);
    expect(screen.getByTestId("payment-connection-lost")).toBeInTheDocument();
    const before = statusReads().length;

    fireEvent.click(screen.getByTestId("payment-check-again"));
    await flush(0);

    expect(statusReads().length).toBe(before + 1);
    expect(screen.queryByTestId("payment-connection-lost")).not.toBeInTheDocument();
    expect(screen.getByTestId("ussd-wait")).toBeInTheDocument();
    expectOnlyStatusReads();
  });

  it("a server blip is treated like a dropped connection", async () => {
    apiRequest
      .mockResolvedValueOnce(waiting)
      .mockRejectedValueOnce(new ApiError("internal_error", "boom", { status: 503 }))
      .mockResolvedValue(waiting);
    mount();
    await flush(0);
    await flush(2000);
    expect(screen.getByTestId("payment-connection-lost")).toBeInTheDocument();
    await flush(4000);
    expect(screen.queryByTestId("payment-connection-lost")).not.toBeInTheDocument();
    expectOnlyStatusReads();
  });

  it("when the very first read fails, shows the error with Check again, then recovers when back online", async () => {
    apiRequest.mockRejectedValueOnce(offline()).mockResolvedValue(waiting);
    mount();
    await flush(0);
    expect(screen.getByTestId("payment-status-error")).toHaveTextContent(pending.error);
    expect(screen.getByTestId("payment-check-again")).toBeInTheDocument();

    await act(async () => {
      window.dispatchEvent(new Event("online"));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(screen.getByTestId("ussd-wait")).toBeInTheDocument();
    expect(screen.queryByTestId("payment-status-error")).not.toBeInTheDocument();
    expectOnlyStatusReads();
  });

  it("a locked phone: checks straight away when the screen comes back on", async () => {
    apiRequest.mockResolvedValueOnce(waiting).mockResolvedValue(approved);
    mount();
    await flush(0);
    expect(screen.getByTestId("ussd-wait")).toBeInTheDocument();
    const before = statusReads().length;

    Object.defineProperty(document, "visibilityState", {
      value: "visible",
      configurable: true,
    });
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
      await vi.advanceTimersByTimeAsync(0);
    });

    expect(statusReads().length).toBe(before + 1);
    expect(screen.getByTestId("payment-confirming")).toBeInTheDocument();
    expectOnlyStatusReads();
  });

  it("does not read again once the payment has finished", async () => {
    apiRequest.mockResolvedValueOnce({ ...waiting, status: "failed" });
    mount();
    await flush(0);
    const before = statusReads().length;
    await act(async () => {
      window.dispatchEvent(new Event("online"));
      await vi.advanceTimersByTimeAsync(20_000);
    });
    expect(statusReads().length).toBe(before);
  });

  it("a real refusal (not a connection problem) shows the error and a read-only Check again", async () => {
    apiRequest.mockRejectedValueOnce(new ApiError("forbidden", "no", { status: 403 }));
    mount();
    await flush(0);
    expect(screen.getByTestId("payment-status-error")).toBeInTheDocument();
    expect(screen.getByTestId("payment-check-again")).toBeInTheDocument();
    expectOnlyStatusReads();
  });

  it("after the buyer taps Try again, the new wait can be checked and a late approval is seen", async () => {
    apiRequest.mockImplementation(async (endpoint: string, init?: { method?: string }) => {
      if (endpoint.startsWith("/payments/retry")) {
        expect(init?.method).toBe("POST");
        return { payment_id: "pay-2", status: "ussd_pushed", order_count: 1 };
      }
      const reads = statusReads().length;
      if (reads === 1) return { ...waiting, status: "failed" };
      if (reads === 2) return waiting;
      return approved;
    });
    mount();
    await flush(0);
    fireEvent.click(screen.getByRole("button", { name: pending.retry }));
    await flush(0);
    expect(screen.getByTestId("ussd-wait")).toBeInTheDocument();

    await act(async () => {
      window.dispatchEvent(new Event("online"));
      await vi.advanceTimersByTimeAsync(0);
    });
    await flush(2000);
    expect(screen.getByTestId("payment-confirming")).toBeInTheDocument();
    // The only write is the one the buyer asked for.
    const writes = apiRequest.mock.calls.filter(([, init]) => init?.method === "POST");
    expect(writes).toHaveLength(1);
  });

  it("an empty answer (connection cut mid-reply) is treated as a dropped connection and checking goes on", async () => {
    apiRequest
      .mockResolvedValueOnce(waiting)
      .mockResolvedValueOnce(null)
      .mockResolvedValue(approved);
    mount();
    await flush(0);
    await flush(2000);
    expect(screen.getByTestId("payment-connection-lost")).toBeInTheDocument();
    await flush(4000);
    expect(screen.getByTestId("payment-confirming")).toBeInTheDocument();
    expectOnlyStatusReads();
  });
});
