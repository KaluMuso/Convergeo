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

describe("StockEditor validation focus", () => {
  it("focuses the delta field with aria-invalid on a bad adjustment", async () => {
    Element.prototype.scrollIntoView = vi.fn();
    const adjustStock = vi.fn();
    const client = {
      getStock: vi.fn().mockResolvedValue(snapshot),
      adjustStock,
    } as unknown as ReturnType<typeof createManageClient>;
    render(<StockEditor listingId="listing" ownerId="owner" client={client} />);
    const delta = await screen.findByTestId("stock-delta-input");
    fireEvent.change(delta, { target: { value: "bad" } });
    fireEvent.change(screen.getByLabelText("reason"), { target: { value: "count" } });
    fireEvent.click(screen.getByTestId("stock-apply"));
    await waitFor(() => expect(delta).toHaveFocus());
    expect(delta).toHaveAttribute("aria-invalid", "true");
    expect(adjustStock).not.toHaveBeenCalled();
  });
});
