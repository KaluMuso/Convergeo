import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it } from "vitest";

import en from "../../../../../../packages/i18n/messages/en/vendor.json";
import { VendorNavCapabilitiesProvider } from "../../_components/vendor-nav-capabilities-context";
import { BUSINESS_TYPES } from "../../_lib/business-type";

import { FIRST_WEEK_STEPS, FirstWeekChecklist } from "./first-week-checklist";

import type { VendorNavCapabilities } from "../../../../lib/nav-capabilities";
import type { BusinessType } from "../../_lib/business-type";

const allOn = new Proxy({} as VendorNavCapabilities, { get: () => true });

function renderChecklist(type: BusinessType, capabilities: VendorNavCapabilities) {
  return render(
    <NextIntlClientProvider locale="en" messages={{ vendor: en }}>
      <VendorNavCapabilitiesProvider capabilities={capabilities}>
        <FirstWeekChecklist locale="en" type={type} />
      </VendorNavCapabilitiesProvider>
    </NextIntlClientProvider>,
  );
}

afterEach(cleanup);

describe("FirstWeekChecklist", () => {
  it.each(BUSINESS_TYPES)("has a label for every %s step", (type) => {
    renderChecklist(type, allOn);
    const links = screen.getAllByRole("link");
    expect(links).toHaveLength(FIRST_WEEK_STEPS[type].length);
    for (const link of links) {
      expect(link.textContent).not.toContain("firstWeek");
    }
  });

  it("never links to a screen that is switched off", () => {
    renderChecklist("shop", { listings: true, profile: true } as VendorNavCapabilities);
    expect(screen.getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual([
      "/en/listings/new",
      "/en/profile",
    ]);
  });

  it("renders nothing when every step is switched off", () => {
    const { container } = renderChecklist("transporter", {} as VendorNavCapabilities);
    expect(container).toBeEmptyDOMElement();
  });
});
