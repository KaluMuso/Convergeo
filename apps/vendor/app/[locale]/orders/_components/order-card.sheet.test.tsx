// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@vergeo/config";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import vendorMessages from "../../../../../../packages/i18n/messages/en/vendor.json";

import { OrderCard } from "./order-card";

const confirm = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "t" }, loading: false }),
}));
vi.mock("./orders-queue-client", () => ({
  createOrdersQueueClient: () => ({ confirm }),
}));

afterEach(() => {
  cleanup();
  confirm.mockReset();
});

const order = {
  id: "11111111-2222-3333-4444-555555555555",
  status: "paid",
  fulfilment: "delivery",
  total_ngwee: 5000,
  item_count: 1,
  preview_title: "Phone case",
  created_at: "2026-12-11T08:00:00.000Z",
  available_actions: ["confirm" as const],
  urgency: 0,
};

describe("OrderCard confirm sheet", () => {
  it("uses a per-action title and shows a failure inside the sheet", async () => {
    confirm.mockRejectedValue(new ApiError("internal_error", "boom", { status: 500 }));
    const onError = vi.fn();
    render(
      <NextIntlClientProvider locale="en" messages={{ vendor: vendorMessages }}>
        <ul>
          <OrderCard locale="en" order={order} onUpdated={vi.fn()} onError={onError} />
        </ul>
      </NextIntlClientProvider>,
    );
    fireEvent.click(
      screen.getByRole("button", {
        name: vendorMessages.orders.actions.confirm,
      }),
    );
    expect(
      await screen.findByRole("heading", {
        name: "Do you have this order ready to sell?",
      }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Yes, continue" }));
    await waitFor(() =>
      expect(screen.getByTestId("vendor-order-sheet-error")).toHaveTextContent(
        vendorMessages.submitErrors.serverFallback,
      ),
    );
    expect(screen.getByRole("dialog")).toContainElement(
      screen.getByTestId("vendor-order-sheet-error"),
    );
  });

  it("offers refresh when the order changed on the server", async () => {
    confirm.mockRejectedValue(new ApiError("order_invalid_transition", "stale", { status: 409 }));
    const onRefresh = vi.fn();
    render(
      <NextIntlClientProvider locale="en" messages={{ vendor: vendorMessages }}>
        <ul>
          <OrderCard
            locale="en"
            order={order}
            onUpdated={vi.fn()}
            onError={vi.fn()}
            onRefresh={onRefresh}
          />
        </ul>
      </NextIntlClientProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: vendorMessages.orders.actions.confirm }));
    fireEvent.click(await screen.findByRole("button", { name: "Yes, continue" }));
    expect(await screen.findByTestId("vendor-order-sheet-error")).toHaveTextContent(
      vendorMessages.orders.errors.invalidTransition,
    );
    fireEvent.click(screen.getByRole("button", { name: vendorMessages.orders.errors.refresh }));
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });
});
