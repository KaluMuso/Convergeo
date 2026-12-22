// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@vergeo/config";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, expect, it, vi } from "vitest";

import vendor from "../../../../../../packages/i18n/messages/en/vendor.json";

import { SmartInvoiceField } from "./smart-invoice-field";

import type { OrderDetail } from "./action-bar";
import type { TaxIdsClient } from "../../_lib/tax-ids/client";

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "t" }, loading: false }),
}));

afterEach(cleanup);

const ORDER_ID = "0d000000-0000-4000-8000-000000001031";

function order(partial: Partial<OrderDetail>): OrderDetail {
  return {
    id: ORDER_ID,
    status: "completed",
    fulfilment: "pickup",
    cod: false,
    paid: true,
    delivery_fee_ngwee: 0,
    created_at: "2026-01-01T00:00:00Z",
    customer_id: "c1",
    items: [],
    timeline: [],
    available_actions: [],
    ...partial,
  };
}

function unavailableError() {
  return new ApiError("service_unavailable", "unavailable", {
    status: 503,
    details: { message_key: "vendor.taxIds.errors.unavailable" },
  });
}

function setup(orderRow: OrderDetail, client: TaxIdsClient) {
  render(
    <NextIntlClientProvider locale="en" messages={{ vendor }}>
      <SmartInvoiceField order={orderRow} client={client} />
    </NextIntlClientProvider>,
  );
}

it("shows unavailable message but keeps the Smart Invoice field", async () => {
  const client = {
    getTpin: vi.fn(),
    putTpin: vi.fn(),
    getSmartInvoiceNo: vi.fn().mockRejectedValue(unavailableError()),
    putSmartInvoiceNo: vi.fn(),
  } as unknown as TaxIdsClient;
  setup(order({}), client);
  expect(await screen.findByTestId("vendor-smart-invoice-unavailable")).toBeInTheDocument();
  expect(screen.getByTestId("vendor-smart-invoice-input")).toBeInTheDocument();
});

it("disables save on unpaid non-COD orders", async () => {
  const client = {
    getTpin: vi.fn(),
    putTpin: vi.fn(),
    getSmartInvoiceNo: vi.fn().mockResolvedValue({
      order_id: ORDER_ID,
      seller_smart_invoice_no: null,
      seller_smart_invoice_no_set_at: null,
    }),
    putSmartInvoiceNo: vi.fn(),
  } as unknown as TaxIdsClient;
  setup(order({ paid: false, cod: false, status: "placed" }), client);
  expect(await screen.findByTestId("vendor-smart-invoice-not-yet")).toBeInTheDocument();
  expect(screen.getByTestId("vendor-smart-invoice-save")).toBeDisabled();
});

it("validates Smart Invoice format before save", async () => {
  const client = {
    getTpin: vi.fn(),
    putTpin: vi.fn(),
    getSmartInvoiceNo: vi.fn().mockResolvedValue({
      order_id: ORDER_ID,
      seller_smart_invoice_no: null,
      seller_smart_invoice_no_set_at: null,
    }),
    putSmartInvoiceNo: vi.fn(),
  } as unknown as TaxIdsClient;
  setup(order({}), client);
  fireEvent.change(await screen.findByTestId("vendor-smart-invoice-input"), {
    target: { value: "bad#" },
  });
  fireEvent.click(screen.getByTestId("vendor-smart-invoice-save"));
  expect(client.putSmartInvoiceNo).not.toHaveBeenCalled();
  expect(screen.getByRole("alert")).toHaveTextContent("Use letters, digits");
});

it("saves a valid Smart Invoice number on a paid order", async () => {
  const client = {
    getTpin: vi.fn(),
    putTpin: vi.fn(),
    getSmartInvoiceNo: vi.fn().mockResolvedValue({
      order_id: ORDER_ID,
      seller_smart_invoice_no: null,
      seller_smart_invoice_no_set_at: null,
    }),
    putSmartInvoiceNo: vi.fn().mockResolvedValue({
      order_id: ORDER_ID,
      seller_smart_invoice_no: "SI-7",
      seller_smart_invoice_no_set_at: "2026-01-02T00:00:00Z",
    }),
  } as unknown as TaxIdsClient;
  setup(order({}), client);
  fireEvent.change(await screen.findByTestId("vendor-smart-invoice-input"), {
    target: { value: "SI-7" },
  });
  fireEvent.click(screen.getByTestId("vendor-smart-invoice-save"));
  await waitFor(() => expect(client.putSmartInvoiceNo).toHaveBeenCalledWith(ORDER_ID, "SI-7"));
});

it("does not save over a stored value after the load fails", async () => {
  const client = {
    getTpin: vi.fn(),
    putTpin: vi.fn(),
    getSmartInvoiceNo: vi.fn(),
    putSmartInvoiceNo: vi.fn(),
  } as unknown as TaxIdsClient;
  vi.mocked(client.getSmartInvoiceNo).mockRejectedValue(
    new ApiError("internal", "boom", { status: 500 }),
  );
  setup(order({}), client);
  await screen.findByTestId("vendor-smart-invoice-unavailable");
  const save = screen.getByTestId("vendor-smart-invoice-save");
  expect(save).toBeDisabled();
  fireEvent.click(save);
  expect(client.putSmartInvoiceNo).not.toHaveBeenCalled();
  fireEvent.change(screen.getByTestId("vendor-smart-invoice-input"), {
    target: { value: "1002003004" },
  });
  expect(save).toBeEnabled();
});
