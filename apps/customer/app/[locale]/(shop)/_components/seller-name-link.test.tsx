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

  it("flow variant lets the name clip like text instead of dropping out as a box", () => {
    render(
      <SoldByVendorLabel
        template="Sold by {vendor}"
        locale="en"
        vendorSlug="alpha-electronics"
        vendorName="Alpha Electronics"
        variant="flow"
        data-testid="vendor-link"
      />,
    );

    const link = screen.getByTestId("vendor-link");
    expect(link).toHaveAttribute("href", "/en/v/alpha-electronics");
    // A box (inline-flex) or its own truncate is cut whole to "..." in a narrow card.
    expect(link.className).not.toMatch(/inline-flex|truncate/);
    // Padding keeps the tap area as tall as before when the name fits on one line.
    expect(link.className).toMatch(/\bpt-1\.5\b/);
    expect(link.className).toMatch(/\bpb-2\.5\b/);
  });

  it("default variant keeps the 44px tall link", () => {
    render(
      <SoldByVendorLabel
        template="Sold by {vendor}"
        locale="en"
        vendorSlug="alpha-electronics"
        vendorName="Alpha Electronics"
        data-testid="vendor-link"
      />,
    );

    expect(screen.getByTestId("vendor-link").className).toContain("min-h-11");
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
