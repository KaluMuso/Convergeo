import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { SoldByVendorLabel } from "./seller-name-link";

describe("SoldByVendorLabel flow tap target", () => {
  afterEach(() => {
    cleanup();
  });

  it("extends the flow link hit area to 44px without inline-flex", () => {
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
    expect(link.className).toMatch(/before:h-11/);
    expect(link.className).not.toMatch(/inline-flex|truncate/);
  });
});
