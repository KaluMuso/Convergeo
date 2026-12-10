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

function taxIdsError(code: "notOwner" | "noBusiness" | "orderNotPaid", status = 403) {
  return new ApiError("forbidden", "denied", {
    status,
    details: { message_key: `vendor.taxIds.errors.${code}` },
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

it("clears a saved Smart Invoice number when the field is emptied", async () => {
  const client = {
    getTpin: vi.fn(),
    putTpin: vi.fn(),
    getSmartInvoiceNo: vi.fn().mockResolvedValue({
      order_id: ORDER_ID,
      seller_smart_invoice_no: "SI-OLD",
      seller_smart_invoice_no_set_at: "2026-01-01T00:00:00Z",
    }),
    putSmartInvoiceNo: vi.fn().mockResolvedValue({
      order_id: ORDER_ID,
      seller_smart_invoice_no: null,
      seller_smart_invoice_no_set_at: null,
    }),
  } as unknown as TaxIdsClient;
  setup(order({}), client);
  fireEvent.change(await screen.findByTestId("vendor-smart-invoice-input"), {
    target: { value: "" },
  });
  fireEvent.click(screen.getByTestId("vendor-smart-invoice-save"));
  await waitFor(() => expect(client.putSmartInvoiceNo).toHaveBeenCalledWith(ORDER_ID, null));
});

it("rejects Smart Invoice numbers longer than 64 characters before save", async () => {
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
  const tooLong = `Z${"0".repeat(64)}`;
  fireEvent.change(await screen.findByTestId("vendor-smart-invoice-input"), {
    target: { value: tooLong },
  });
  fireEvent.click(screen.getByTestId("vendor-smart-invoice-save"));
  expect(client.putSmartInvoiceNo).not.toHaveBeenCalled();
  expect(screen.getByRole("alert")).toHaveTextContent("Use letters, digits");
});

it("shows orderNotPaid when the API rejects an ineligible order", async () => {
  const client = {
    getTpin: vi.fn(),
    putTpin: vi.fn(),
    getSmartInvoiceNo: vi.fn().mockResolvedValue({
      order_id: ORDER_ID,
      seller_smart_invoice_no: null,
      seller_smart_invoice_no_set_at: null,
    }),
    putSmartInvoiceNo: vi.fn().mockRejectedValue(taxIdsError("orderNotPaid", 422)),
  } as unknown as TaxIdsClient;
  setup(order({ paid: true }), client);
  fireEvent.change(await screen.findByTestId("vendor-smart-invoice-input"), {
    target: { value: "SI-9" },
  });
  fireEvent.click(screen.getByTestId("vendor-smart-invoice-save"));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "You can only add a Smart Invoice number on a paid or pay-on-delivery order that is not cancelled.",
  );
});

it("shows notOwner when a non-owner tries to save", async () => {
  const client = {
    getTpin: vi.fn(),
    putTpin: vi.fn(),
    getSmartInvoiceNo: vi.fn().mockResolvedValue({
      order_id: ORDER_ID,
      seller_smart_invoice_no: null,
      seller_smart_invoice_no_set_at: null,
    }),
    putSmartInvoiceNo: vi.fn().mockRejectedValue(taxIdsError("notOwner")),
  } as unknown as TaxIdsClient;
  setup(order({}), client);
  fireEvent.change(await screen.findByTestId("vendor-smart-invoice-input"), {
    target: { value: "SI-2" },
  });
  fireEvent.click(screen.getByTestId("vendor-smart-invoice-save"));
  expect(await screen.findByTestId("vendor-smart-invoice-unavailable")).toHaveTextContent(
    "Only the business owner can change the TPIN.",
  );
});

it("shows noBusiness when business linkage is missing", async () => {
  const client = {
    getTpin: vi.fn(),
    putTpin: vi.fn(),
    getSmartInvoiceNo: vi.fn().mockResolvedValue({
      order_id: ORDER_ID,
      seller_smart_invoice_no: null,
      seller_smart_invoice_no_set_at: null,
    }),
    putSmartInvoiceNo: vi.fn().mockRejectedValue(taxIdsError("noBusiness")),
  } as unknown as TaxIdsClient;
  setup(order({}), client);
  fireEvent.change(await screen.findByTestId("vendor-smart-invoice-input"), {
    target: { value: "SI-3" },
  });
  fireEvent.click(screen.getByTestId("vendor-smart-invoice-save"));
  expect(await screen.findByTestId("vendor-smart-invoice-unavailable")).toHaveTextContent(
    "Link your shop to a registered business before adding a TPIN.",
  );
});
