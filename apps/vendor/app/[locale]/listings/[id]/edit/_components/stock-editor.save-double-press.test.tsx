// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { StockEditor } from "./stock-editor";

import type { createManageClient, StockContext } from "../_lib/manage-client";

const { translate } = vi.hoisted(() => ({ translate: (key: string) => key }));
vi.mock("next-intl", () => ({ useTranslations: () => translate }));

const snapshot: StockContext = {
  listing_id: "listing",
  branch_tracked: false,
  stock_qty: 4,
  stock_mode: "tracked",
  sale_unit: "each",
  unit_step_milli: 1000,
  branches: [],
  has_active_location: true,
};

afterEach(() => {
  cleanup();
  sessionStorage.clear();
});

describe("StockEditor apply button", () => {
  it("sends only one adjust when apply is double-pressed", async () => {
    let resolve!: () => void;
    const adjustStock = vi.fn(
      () =>
        new Promise((res) => {
          resolve = () =>
            res({
              ok: true,
              old_qty: 4,
              new_qty: 6,
              operation_id: "op-1",
            });
        }),
    );
    const client = {
      getStock: vi.fn().mockResolvedValue(snapshot),
      adjustStock,
    } as unknown as ReturnType<typeof createManageClient>;
    render(<StockEditor listingId="listing" ownerId="owner" client={client} />);
    fireEvent.change(await screen.findByTestId("stock-delta-input"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("reason"), { target: { value: "restock" } });
    const apply = screen.getByTestId("stock-apply");
    fireEvent.click(apply);
    fireEvent.click(apply);
    await waitFor(() => expect(adjustStock).toHaveBeenCalledTimes(1));
    expect(apply).toHaveAttribute("aria-disabled", "true");
    expect(apply).not.toBeDisabled();
    resolve();
  });
});
