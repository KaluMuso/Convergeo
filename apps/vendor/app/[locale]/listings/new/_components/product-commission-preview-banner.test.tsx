import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import en from "../../../../../../../packages/i18n/messages/en/vendor.json";

import { ProductCommissionPreviewBanner } from "./product-commission-preview-banner";

import type { CommissionPreview } from "../_lib/types";
import type { VendorCommissionOverrideSnapshot } from "../_lib/use-vendor-commission-override";

const category: CommissionPreview = {
  category_key: "default",
  rate_bps: 500,
  rate_percent: 5,
};

const labels = {
  heading: en.listings.commission.heading,
  body: en.listings.commission.body,
  rate: en.listings.commission.rate,
  foundingLine: en.listings.commission.foundingLine,
  nonProductsNote: en.listings.commission.nonProductsNote,
};

function renderBanner(overrideSnapshot: VendorCommissionOverrideSnapshot) {
  return render(
    <ProductCommissionPreviewBanner
      locale="en"
      categoryCommission={category}
      categoryName="Phones"
      overrideSnapshot={overrideSnapshot}
      labels={labels}
    />,
  );
}

afterEach(() => {
  cleanup();
});

describe("ProductCommissionPreviewBanner", () => {
  it("shows the category rate when no override is active", () => {
    renderBanner({ loadState: "ready", active: null });
    expect(screen.getByTestId("product-commission-preview")).toHaveTextContent("5%");
    expect(screen.queryByTestId("commission-founding-line")).not.toBeInTheDocument();
  });

  it("shows the founding vendor line and 0% when an override is active", () => {
    renderBanner({
      loadState: "ready",
      active: {
        override_id: "ovr-1",
        rate_bps: 0,
        rate_percent: 0,
        ends_at: "2026-03-01T14:00:00+00:00",
      },
    });
    expect(screen.getByTestId("product-commission-preview")).toHaveTextContent("0%");
    expect(screen.getByTestId("commission-founding-line")).toHaveTextContent(
      "Founding vendor: 0% commission until",
    );
  });

  it("falls back to the category rate while loading", () => {
    renderBanner({ loadState: "loading", active: null });
    expect(screen.getByTestId("product-commission-preview")).toHaveTextContent("5%");
    expect(screen.queryByTestId("commission-founding-line")).not.toBeInTheDocument();
    expect(screen.getByTestId("product-commission-preview")).toHaveAttribute("aria-busy", "true");
  });

  it("falls back to the category rate on fetch error", () => {
    renderBanner({
      loadState: "error",
      active: {
        override_id: "ignored",
        rate_bps: 0,
        rate_percent: 0,
        ends_at: "2026-03-01T14:00:00+00:00",
      },
    });
    expect(screen.getByTestId("product-commission-preview")).toHaveTextContent("5%");
    expect(screen.queryByTestId("commission-founding-line")).not.toBeInTheDocument();
  });
});
