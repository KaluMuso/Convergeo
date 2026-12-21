import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { SoldByVendorLabel } from "./seller-name-link";

describe("SoldByVendorLabel", () => {
  afterEach(() => {
    cleanup();
  });

  it("keeps the Sold by prefix and links only the vendor name", () => {
    render(
      <SoldByVendorLabel
        template="Sold by {vendor}"
        locale="en"
        vendorSlug="alpha-electronics"
        vendorName="Alpha Electronics"
        data-testid="vendor-link"
      />,
    );

    expect(screen.getByText("Sold by", { exact: false }).textContent).toBe(
      "Sold by Alpha Electronics",
    );
    expect(screen.getByTestId("vendor-link")).toHaveAttribute("href", "/en/v/alpha-electronics");
  });

  it("renders plain text when no slug is present", () => {
    render(
      <SoldByVendorLabel
        template="Sold by {vendor}"
        locale="en"
        vendorSlug={null}
        vendorName="Alpha Electronics"
      />,
    );

    expect(screen.getByText("Sold by Alpha Electronics")).toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });
});
