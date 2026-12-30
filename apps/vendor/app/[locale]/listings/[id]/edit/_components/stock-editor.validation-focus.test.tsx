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

  it("focuses the reason field when the reason is missing and shows one message", async () => {
    Element.prototype.scrollIntoView = vi.fn();
    const adjustStock = vi.fn();
    const client = {
      getStock: vi.fn().mockResolvedValue(snapshot),
      adjustStock,
    } as unknown as ReturnType<typeof createManageClient>;
    render(<StockEditor listingId="listing" ownerId="owner" client={client} />);
    const delta = await screen.findByTestId("stock-delta-input");
    const reason = screen.getByLabelText("reason");
    fireEvent.change(delta, { target: { value: "2" } });
    fireEvent.click(screen.getByTestId("stock-apply"));
    await waitFor(() => expect(reason).toHaveFocus());
    expect(reason).toHaveAttribute("aria-invalid", "true");
    expect(delta).not.toHaveAttribute("aria-invalid", "true");
    expect(screen.getAllByText("invalid")).toHaveLength(1);
    expect(adjustStock).not.toHaveBeenCalled();
  });

  it("focuses the branch field when no branch is selected and shows one message", async () => {
    Element.prototype.scrollIntoView = vi.fn();
    const branchSnapshot: StockContext = {
      ...snapshot,
      branch_tracked: true,
      branches: [{ location_id: "branch-a", label: "Branch A", stock_qty: 10, active: true }],
    };
    const adjustStock = vi.fn();
    const client = {
      getStock: vi.fn().mockResolvedValue(branchSnapshot),
      adjustStock,
    } as unknown as ReturnType<typeof createManageClient>;
    render(<StockEditor listingId="listing" ownerId="owner" client={client} />);
    const delta = await screen.findByTestId("stock-delta-input");
    const branch = await screen.findByLabelText("branch");
    fireEvent.change(delta, { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("reason"), { target: { value: "count" } });
    fireEvent.click(screen.getByTestId("stock-apply"));
    await waitFor(() => expect(branch).toHaveFocus());
    expect(branch).toHaveAttribute("aria-invalid", "true");
    expect(delta).not.toHaveAttribute("aria-invalid", "true");
    expect(screen.getAllByText("invalid")).toHaveLength(1);
    expect(adjustStock).not.toHaveBeenCalled();
  });
});
