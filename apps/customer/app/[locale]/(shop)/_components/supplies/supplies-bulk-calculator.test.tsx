import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@vergeo/i18n", () => ({
  formatK: (ngwee: number) =>
    `K${(ngwee / 100).toLocaleString("en-ZM", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`,
}));

import { SuppliesBulkCalculator } from "./supplies-bulk-calculator";

const TIERS = [
  { min_qty: 10, price_ngwee: 4_000 },
  { min_qty: 50, price_ngwee: 3_500 },
];

const labels = {
  heading: "Bulk calculator",
  qtyLabel: "Quantity",
  qtyAria: "Qty",
  unitPrice: "Unit",
  total: "Total",
  moqError: "MOQ 10",
  addDisabledAria: "Below MOQ",
  addLabel: "Request quote",
};

describe("SuppliesBulkCalculator", () => {
  afterEach(() => cleanup());

  it("uses a glass card and disables quote action below MOQ", async () => {
    const user = userEvent.setup();
    render(
      <SuppliesBulkCalculator basePriceNgwee={5_000} moq={10} priceTiers={TIERS} labels={labels} />,
    );

    expect(screen.getByTestId("supplies-bulk-calculator")).toHaveClass("v-glass--card");
    const button = screen.getByTestId("supplies-quote-btn");
    expect(button).toHaveAttribute("aria-disabled", "false");

    await user.clear(screen.getByTestId("supplies-qty-input"));
    await user.type(screen.getByTestId("supplies-qty-input"), "5");
    expect(screen.getByTestId("supplies-moq-error")).toBeInTheDocument();
    expect(button).toHaveAttribute("aria-disabled", "true");

    await user.clear(screen.getByTestId("supplies-qty-input"));
    await user.type(screen.getByTestId("supplies-qty-input"), "50");
    expect(screen.getByText("K35.00")).toBeInTheDocument();
    expect(screen.getByText("K1,750.00")).toBeInTheDocument();
    expect(button).toHaveAttribute("aria-disabled", "false");
  });

  it("disables on empty, zero and non-numeric input", async () => {
    const user = userEvent.setup();
    render(
      <SuppliesBulkCalculator
        basePriceNgwee={1_000}
        moq={1}
        priceTiers={[{ min_qty: 1, price_ngwee: 1_000 }]}
        labels={labels}
      />,
    );
    const button = screen.getByTestId("supplies-quote-btn");
    await user.clear(screen.getByTestId("supplies-qty-input"));
    expect(button).toHaveAttribute("aria-disabled", "true");
    await user.type(screen.getByTestId("supplies-qty-input"), "0");
    expect(button).toHaveAttribute("aria-disabled", "true");
    await user.clear(screen.getByTestId("supplies-qty-input"));
    await user.type(screen.getByTestId("supplies-qty-input"), "abc");
    expect(button).toHaveAttribute("aria-disabled", "true");
  });

  it("handles huge quantities without rounding drift", async () => {
    const user = userEvent.setup();
    render(
      <SuppliesBulkCalculator
        basePriceNgwee={5_000}
        moq={1}
        priceTiers={[{ min_qty: 1, price_ngwee: 3_000 }]}
        labels={labels}
      />,
    );
    await user.clear(screen.getByTestId("supplies-qty-input"));
    await user.type(screen.getByTestId("supplies-qty-input"), "1000000");
    expect(screen.getByText("K30,000,000.00")).toBeInTheDocument();
  });
});
