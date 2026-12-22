// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@vergeo/config";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, expect, it, vi } from "vitest";

import vendor from "../../../../../../packages/i18n/messages/en/vendor.json";

import { TpinFieldCard } from "./tpin-field-card";

import type { TaxIdsClient } from "../../_lib/tax-ids/client";

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "t" }, loading: false }),
}));

afterEach(cleanup);

function unavailableError() {
  return new ApiError("service_unavailable", "unavailable", {
    status: 503,
    details: { message_key: "vendor.taxIds.errors.unavailable" },
  });
}

function setup(client: TaxIdsClient) {
  render(
    <NextIntlClientProvider locale="en" messages={{ vendor }}>
      <TpinFieldCard client={client} />
    </NextIntlClientProvider>,
  );
}

it("shows unavailable message but keeps the TPIN field visible", async () => {
  const client = {
    getTpin: vi.fn().mockRejectedValue(unavailableError()),
    putTpin: vi.fn(),
    getSmartInvoiceNo: vi.fn(),
    putSmartInvoiceNo: vi.fn(),
  } as unknown as TaxIdsClient;
  setup(client);
  expect(await screen.findByTestId("vendor-tpin-unavailable")).toHaveTextContent(
    "Tax ID fields are not available yet",
  );
  expect(screen.getByTestId("vendor-tpin-input")).toBeInTheDocument();
});

it("blocks save on client validation errors", async () => {
  const client = {
    getTpin: vi.fn().mockResolvedValue({ tpin: null, tpin_verified_at: null }),
    putTpin: vi.fn(),
    getSmartInvoiceNo: vi.fn(),
    putSmartInvoiceNo: vi.fn(),
  } as unknown as TaxIdsClient;
  setup(client);
  const input = await screen.findByTestId("vendor-tpin-input");
  fireEvent.change(input, { target: { value: "123" } });
  fireEvent.click(screen.getByTestId("vendor-tpin-save"));
  expect(client.putTpin).not.toHaveBeenCalled();
  expect(screen.getByRole("alert")).toHaveTextContent("Enter exactly 10 digits");
});

it("saves a normalised TPIN", async () => {
  const client = {
    getTpin: vi.fn().mockResolvedValue({ tpin: null, tpin_verified_at: null }),
    putTpin: vi.fn().mockResolvedValue({ tpin: "1002003004", tpin_verified_at: null }),
    getSmartInvoiceNo: vi.fn(),
    putSmartInvoiceNo: vi.fn(),
  } as unknown as TaxIdsClient;
  setup(client);
  fireEvent.change(await screen.findByTestId("vendor-tpin-input"), {
    target: { value: "1002 003 004" },
  });
  fireEvent.click(screen.getByTestId("vendor-tpin-save"));
  await waitFor(() => expect(client.putTpin).toHaveBeenCalledWith("1002003004"));
});

it("does not save over a stored value after the load fails", async () => {
  const client = {
    getTpin: vi.fn(),
    putTpin: vi.fn(),
    getSmartInvoiceNo: vi.fn(),
    putSmartInvoiceNo: vi.fn(),
  } as unknown as TaxIdsClient;
  vi.mocked(client.getTpin).mockRejectedValue(new ApiError("internal", "boom", { status: 500 }));
  setup(client);
  await screen.findByTestId("vendor-tpin-unavailable");
  const save = screen.getByTestId("vendor-tpin-save");
  expect(save).toBeDisabled();
  fireEvent.click(save);
  expect(client.putTpin).not.toHaveBeenCalled();
  fireEvent.change(screen.getByTestId("vendor-tpin-input"), { target: { value: "1002003004" } });
  expect(save).toBeEnabled();
});
