import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { StockEditor } from "./stock-editor";

import type { createManageClient, StockContext } from "../_lib/manage-client";

const { translate } = vi.hoisted(() => ({ translate: (key: string) => key }));
vi.mock("next-intl", () => ({ useTranslations: () => translate }));

const snapshot: StockContext = {
  listing_id: "listing",
  branch_tracked: true,
  stock_qty: null,
  stock_mode: "tracked",
  sale_unit: "each",
  unit_step_milli: 1000,
  branches: [{ location_id: "branch-a", label: "Branch A", stock_qty: 10, active: true }],
};

function setup() {
  const getStock = vi.fn().mockResolvedValue(snapshot);
  const adjustStock = vi.fn();
  const client = { getStock, adjustStock } as unknown as ReturnType<typeof createManageClient>;
  render(<StockEditor listingId="listing" ownerId="owner" client={client} />);
}

afterEach(() => {
  cleanup();
});

// Lives in its own file: the coordinator acceptance gate pins the exact test set
// of stock-editor.test.tsx, so layout checks must not be added there.
describe("stock fields at 360px", () => {
  it("paints inputs with design tokens and lets the fieldset shrink", async () => {
    setup();
    const delta = await screen.findByLabelText("delta");
    const reason = screen.getByLabelText("reason");
    const branch = screen.getByLabelText("branch");
    for (const field of [delta, reason, branch]) {
      expect(field.className).toContain("bg-surface");
      expect(field.className).toContain("text-text");
      expect(field.className).toContain("border-border-input");
      expect(field.className).toContain("min-w-0");
      expect(field.className).toContain("w-full");
      expect(field.className).toContain("min-h-11");
    }
    const fieldset = delta.closest("fieldset");
    expect(fieldset?.className).toContain("min-w-0");
    expect(fieldset?.className).toContain("max-w-full");
    expect(fieldset?.className).toContain("w-full");
  });
});
