// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ToPayPanel } from "./to-pay-panel";

import type { CheckoutGroup, PaymentStatusPayload } from "./orders-api";
import type { ToPayLabels } from "./to-pay-labels";

const push = vi.fn();
const refresh = vi.fn();
const router = { push, refresh };
vi.mock("next/navigation", () => ({
  // One stable object, as in Next.js.
  useRouter: () => router,
}));

const getPaymentStatus = vi.fn();
const retryPayment = vi.fn();
const cancelPaymentAttempt = vi.fn();

vi.mock("./orders-api", () => ({
  createOrdersApiClient: () => ({
    getPaymentStatus,
    retryPayment,
    cancelPaymentAttempt,
  }),
}));

const labels: ToPayLabels = {
  countdownHeadline: "Pay before time runs out",
  within: {
    withinMinutes: "Pay within {minutes}m",
    withinHoursOnly: "Pay within {hours}h",
    withinHoursMinutes: "Pay within {hours}h {minutes}m",
    withinDaysHoursMinutes: "Pay within {days}d {hours}h {minutes}m",
    expired: "Expired",
  },
  payWithinAriaLabel: "Time left: {time}",
  priceTotal: "Total",
  vendorLine: "From {vendor}",
  itemCount: "{count} items",
  viewOrder: "View",
  phoneLabel: "Phone",
  phoneHelp: "Help",
  phonePlaceholder: "97…",
  networkLegend: "Network",
  railMtn: "MTN",
  railAirtel: "Airtel",
  payAll: "Pay all",
  payOne: "Pay now",
  paying: "Paying",
  inProgress: "In progress",
  cancelPrompt: "Cancel attempt",
  cancelConfirmTitle: "Cancel?",
  cancelConfirmBody: "Sure?",
  cancelConfirmAction: "Yes cancel",
  cancelConfirmDismiss: "No",
  cancelling: "Cancelling",
  cancelError: "Cancel failed",
  cancelCollected: "Already paid",
  errors: {
    invalidPhone: "Bad phone",
    railMismatch: "Mismatch",
    railZamtel: "Zamtel",
    inFlight: "Busy",
    generic: "Error",
  },
};

const group: CheckoutGroup = {
  checkout_group_id: "11111111-1111-4111-8111-111111111111",
  created_at: "2026-12-07T10:00:00Z",
  total_ngwee: 10_000,
  awaiting_payment_count: 2,
  awaiting_payment_total_ngwee: 10_000,
  pay_by: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
  orders: [
    {
      id: "aaaa",
      vendor_id: "v1",
      vendor_name: "Alpha",
      status: "placed",
      fulfilment: "delivery",
      cod: false,
      paid: false,
      payment_mode: "prepaid",
      total_ngwee: 6000,
      item_count: 1,
      created_at: "2026-12-07T10:00:00Z",
      awaiting_payment: true,
    },
    {
      id: "bbbb",
      vendor_id: "v2",
      vendor_name: "Beta",
      status: "placed",
      fulfilment: "pickup",
      cod: false,
      paid: false,
      payment_mode: "prepaid",
      total_ngwee: 4000,
      item_count: 2,
      created_at: "2026-12-07T10:00:00Z",
      awaiting_payment: true,
    },
  ],
};

const idleStatus: PaymentStatusPayload = {
  checkout_group_id: group.checkout_group_id,
  payment_id: null,
  status: "failed",
  amount_ngwee: 10_000,
  rail: null,
  cod: false,
  order_id: "aaaa",
  payer_phone: null,
};

const waitingStatus: PaymentStatusPayload = {
  ...idleStatus,
  payment_id: "pay-1",
  status: "ussd_pushed",
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

beforeEach(() => {
  getPaymentStatus.mockResolvedValue(idleStatus);
  retryPayment.mockResolvedValue({
    checkout_group_id: group.checkout_group_id,
    payment_id: "pay-2",
    status: "ussd_pushed",
    order_count: 2,
  });
  cancelPaymentAttempt.mockResolvedValue({
    checkout_group_id: group.checkout_group_id,
    result: "cancelled",
  });
});

describe("ToPayPanel", () => {
  it("renders a pay-within countdown strip for a future pay_by", async () => {
    render(<ToPayPanel locale="en" accessToken="token" groups={[group]} labels={labels} />);
    expect(await screen.findByTestId("to-pay-countdown-strip")).toBeInTheDocument();
    expect(await screen.findByTestId("to-pay-within")).toHaveTextContent(/^Pay within /);
  });

  it("shows expiry, refreshes, and disables Pay all when pay_by is in the past", async () => {
    const expired = {
      ...group,
      pay_by: new Date(Date.now() - 60_000).toISOString(),
    };
    render(<ToPayPanel locale="en" accessToken="token" groups={[expired]} labels={labels} />);
    expect(await screen.findByTestId("to-pay-expired")).toHaveTextContent("Expired");
    expect(screen.getByTestId("to-pay-pay")).toBeDisabled();
    expect(refresh).toHaveBeenCalled();
  });

  it("says Pay now when only one order awaits payment", async () => {
    const single = {
      ...group,
      awaiting_payment_count: 1,
      awaiting_payment_total_ngwee: 6000,
      orders: [group.orders[0]!],
    };
    render(<ToPayPanel locale="en" accessToken="token" groups={[single]} labels={labels} />);
    expect(await screen.findByTestId("to-pay-pay")).toHaveTextContent("Pay now");
  });

  it("asks again only while a prompt is open", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      render(<ToPayPanel locale="en" accessToken="token" groups={[group]} labels={labels} />);
      await vi.advanceTimersByTimeAsync(20_000);
      expect(getPaymentStatus).toHaveBeenCalledTimes(1);
      cleanup();
      getPaymentStatus.mockClear();
      getPaymentStatus.mockResolvedValue(waitingStatus);
      render(<ToPayPanel locale="en" accessToken="token" groups={[group]} labels={labels} />);
      await screen.findByTestId("to-pay-in-progress");
      await vi.advanceTimersByTimeAsync(11_000);
      expect(getPaymentStatus.mock.calls.length).toBeGreaterThanOrEqual(3);
    } finally {
      vi.useRealTimers();
    }
  });

  it("keeps Pay all disabled until a valid phone is entered", async () => {
    render(<ToPayPanel locale="en" accessToken="token" groups={[group]} labels={labels} />);
    await screen.findByTestId("to-pay-pay");
    expect(screen.getByTestId("to-pay-pay")).toBeDisabled();
    await userEvent.type(screen.getByTestId("to-pay-phone"), "961234567");
    await waitFor(() => expect(screen.getByTestId("to-pay-pay")).toBeEnabled());
  });

  it("calls retry for Pay all with the checkout group and payer number", async () => {
    render(<ToPayPanel locale="en" accessToken="token" groups={[group]} labels={labels} />);
    await userEvent.type(screen.getByTestId("to-pay-phone"), "961234567");
    await waitFor(() => expect(screen.getByTestId("to-pay-pay")).toBeEnabled());
    await userEvent.click(screen.getByTestId("to-pay-pay"));
    await waitFor(() =>
      expect(retryPayment).toHaveBeenCalledWith({
        checkout_group_id: group.checkout_group_id,
        payer_number: "+260961234567",
        rail: "mtn",
      }),
    );
    expect(push).toHaveBeenCalledWith(
      `/en/checkout/pending/${encodeURIComponent(group.checkout_group_id)}`,
    );
  });

  it("sends an open card payment back to the card page", async () => {
    getPaymentStatus.mockResolvedValue({ ...waitingStatus, status: "initiated", rail: "card" });
    render(
      <ToPayPanel
        locale="en"
        accessToken="token"
        groups={[group]}
        labels={labels}
        cancelMinMs={0}
      />,
    );
    expect(await screen.findByTestId("to-pay-card")).toHaveAttribute(
      "href",
      `/en/checkout/card/pay-1?group=${group.checkout_group_id}`,
    );
    expect(screen.queryByTestId("to-pay-pay")).not.toBeInTheDocument();
    expect(screen.queryByTestId("to-pay-in-progress")).not.toBeInTheDocument();
    expect(screen.queryByTestId("to-pay-cancel-prompt")).not.toBeInTheDocument();
  });

  it("blocks Pay all while a prompt is in progress", async () => {
    getPaymentStatus.mockResolvedValue(waitingStatus);
    render(<ToPayPanel locale="en" accessToken="token" groups={[group]} labels={labels} />);
    await userEvent.type(screen.getByTestId("to-pay-phone"), "961234567");
    await waitFor(() => expect(screen.getByTestId("to-pay-in-progress")).toBeInTheDocument());
    expect(screen.getByTestId("to-pay-pay")).toBeDisabled();
  });

  it("blocks Pay all while retry is in flight", async () => {
    let resolveRetry!: () => void;
    retryPayment.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveRetry = () =>
            resolve({
              checkout_group_id: group.checkout_group_id,
              payment_id: "pay-2",
              status: "ussd_pushed",
              order_count: 2,
            });
        }),
    );
    render(<ToPayPanel locale="en" accessToken="token" groups={[group]} labels={labels} />);
    await userEvent.type(screen.getByTestId("to-pay-phone"), "961234567");
    await waitFor(() => expect(screen.getByTestId("to-pay-pay")).toBeEnabled());
    await userEvent.click(screen.getByTestId("to-pay-pay"));
    await waitFor(() => expect(screen.getByTestId("to-pay-pay")).toBeDisabled());
    resolveRetry();
  });

  it("asks for confirmation before cancel-attempt", async () => {
    getPaymentStatus.mockResolvedValue(waitingStatus);
    render(
      <ToPayPanel
        locale="en"
        accessToken="token"
        groups={[group]}
        labels={labels}
        cancelMinMs={0}
      />,
    );
    await waitFor(() => expect(screen.getByTestId("to-pay-cancel-prompt")).toBeInTheDocument());
    await userEvent.click(screen.getByTestId("to-pay-cancel-prompt"));
    expect(screen.getByTestId("to-pay-cancel-modal")).toBeInTheDocument();
    await userEvent.click(screen.getByTestId("to-pay-cancel-confirm"));
    await waitFor(() => expect(cancelPaymentAttempt).toHaveBeenCalledWith(group.checkout_group_id));
  });
});
