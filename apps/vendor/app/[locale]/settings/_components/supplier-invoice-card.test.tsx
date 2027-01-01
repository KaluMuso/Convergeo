import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import vendorMessages from "../../../../../../packages/i18n/messages/en/vendor.json";

import { SupplierInvoiceCard } from "./supplier-invoice-card";

import type { SupplierInvoiceClient } from "../_lib/supplier-invoice-client";

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "t" } }),
}));

afterEach(cleanup);

function renderCard(client: SupplierInvoiceClient) {
  return render(
    <NextIntlClientProvider locale="en" messages={{ vendor: vendorMessages }}>
      <SupplierInvoiceCard client={client} />
    </NextIntlClientProvider>,
  );
}

function makeClient(overrides: Partial<SupplierInvoiceClient> = {}): SupplierInvoiceClient {
  return {
    list: vi.fn().mockResolvedValue({ items: [] }),
    send: vi.fn().mockResolvedValue({
      id: "i1",
      status: "received",
      received_at: "2026-12-25T10:00:00+00:00",
    }),
    ...overrides,
  } as SupplierInvoiceClient;
}

describe("SupplierInvoiceCard", () => {
  it("shows an empty message when nothing was sent", async () => {
    renderCard(makeClient());
    expect(await screen.findByText("You have not sent a photo yet.")).toBeTruthy();
  });

  it("refuses a file that is not a photo and sends nothing", async () => {
    const client = makeClient();
    renderCard(client);
    const input = screen.getByTestId("supplier-invoice-file");
    fireEvent.change(input, {
      target: { files: [new File(["x"], "a.pdf", { type: "application/pdf" })] },
    });
    expect(await screen.findByText("Choose a JPEG, PNG or WebP photo.")).toBeTruthy();
    expect((screen.getByTestId("supplier-invoice-send") as HTMLButtonElement).disabled).toBe(true);
    expect(client.send).not.toHaveBeenCalled();
  });

  it("sends a photo and shows only a received line, no link or picture", async () => {
    const client = makeClient();
    const { container } = renderCard(client);
    fireEvent.change(screen.getByTestId("supplier-invoice-file"), {
      target: { files: [new File(["x"], "a.jpg", { type: "image/jpeg" })] },
    });
    fireEvent.click(screen.getByTestId("supplier-invoice-send"));
    await waitFor(() => expect(client.send).toHaveBeenCalledTimes(1));
    expect(await screen.findByText("Thank you. We received your photo.")).toBeTruthy();
    expect(screen.getByTestId("supplier-invoice-list").textContent).toContain("Received on");
    expect(container.querySelector("a, img")).toBeNull();
  });

  it("says so when sending fails", async () => {
    const client = makeClient({ send: vi.fn().mockRejectedValue(new Error("no")) });
    renderCard(client);
    fireEvent.change(screen.getByTestId("supplier-invoice-file"), {
      target: { files: [new File(["x"], "a.jpg", { type: "image/jpeg" })] },
    });
    fireEvent.click(screen.getByTestId("supplier-invoice-send"));
    expect(await screen.findByText("We couldn't send the photo. Try again.")).toBeTruthy();
  });
});
