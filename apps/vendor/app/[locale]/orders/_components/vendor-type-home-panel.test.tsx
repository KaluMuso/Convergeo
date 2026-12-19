import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it } from "vitest";

import { VendorTypeHomePanel } from "./vendor-type-home-panel";

const messages = {
  vendor: {
    home: {
      typeViews: {
        eyebrow: "Tailored for {type}",
        types: { shop: "your shop" },
        shop: {
          heading: "Stock first",
          body: "Body",
          links: { stock: "Stock", orders: "Orders" },
        },
      },
    },
  },
};

describe("VendorTypeHomePanel", () => {
  it("renders type-specific shortcuts", () => {
    render(
      <NextIntlClientProvider locale="en" messages={messages}>
        <VendorTypeHomePanel locale="en" type="shop" />
      </NextIntlClientProvider>,
    );
    expect(screen.getByTestId("vendor-type-home-shop")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Stock" }).getAttribute("href")).toBe("/en/listings");
  });
});
