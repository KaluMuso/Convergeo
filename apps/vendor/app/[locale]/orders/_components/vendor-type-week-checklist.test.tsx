import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it } from "vitest";

import { VendorTypeWeekChecklist } from "./vendor-type-week-checklist";

const messages = {
  vendor: {
    typeWeekChecklist: {
      heading: "Your first week",
      shop: {
        intro: "Get ready",
        items: {
          one: { label: "Add listings", href: "/listings/new" },
          two: { label: "Payouts", href: "/payouts" },
          three: { label: "Profile", href: "" },
        },
      },
    },
  },
};

describe("VendorTypeWeekChecklist", () => {
  it("lists three first-week tasks", () => {
    render(
      <NextIntlClientProvider locale="en" messages={messages}>
        <VendorTypeWeekChecklist locale="en" type="shop" />
      </NextIntlClientProvider>,
    );
    expect(screen.getByTestId("vendor-type-week-checklist-shop")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Add listings" }).getAttribute("href")).toBe(
      "/en/listings/new",
    );
  });
});
