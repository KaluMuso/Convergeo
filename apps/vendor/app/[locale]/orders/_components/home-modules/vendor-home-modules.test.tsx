// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it } from "vitest";

import vendorMessages from "../../../../../../../packages/i18n/messages/en/vendor.json";
import { VendorNavCapabilitiesProvider } from "../../../_components/vendor-nav-capabilities-context";

import { VendorHomeModules } from "./vendor-home-modules";

import type { VendorNavCapabilities } from "../../../../../lib/nav-capabilities";
import type { ComponentProps } from "react";

afterEach(() => {
  cleanup();
});

const ALL_NAV: VendorNavCapabilities = {
  home: true,
  orders: true,
  listings: true,
  source: true,
  scan: true,
  returns: true,
  analytics: true,
  services: true,
  events: true,
  rfq: false,
  jobs: false,
  clips: false,
  reviews: true,
  questions: true,
  enquiries: true,
  profile: true,
  payouts: true,
  disputes: true,
  intake: false,
  coupons: false,
  settings: true,
  offers: false,
  extras: true,
  partner: false,
};

function renderModules(
  props: Partial<ComponentProps<typeof VendorHomeModules>> = {},
  nav: VendorNavCapabilities = { ...ALL_NAV, services: false, events: false },
) {
  return render(
    <NextIntlClientProvider locale="en" messages={{ vendor: vendorMessages }}>
      <VendorNavCapabilitiesProvider capabilities={nav}>
        <VendorHomeModules
          locale="en"
          kycCapabilities={{ wholesale: false, organiseEvents: false }}
          counts={{
            products: 0,
            services: null,
            events: null,
            wholesale: null,
          }}
          {...props}
        />
      </VendorNavCapabilitiesProvider>
    </NextIntlClientProvider>,
  );
}

describe("VendorHomeModules", () => {
  it("always shows the products module with an empty-state CTA", () => {
    renderModules();
    expect(screen.getByTestId("vendor-home-module-products")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Add your first product" })).toHaveAttribute(
      "href",
      "/en/listings/new",
    );
  });

  it("shows wholesale when KYC wholesale capability is on", () => {
    renderModules(
      {
        counts: { products: 0, services: null, events: null, wholesale: 0 },
        kycCapabilities: { wholesale: true, organiseEvents: false },
      },
      { ...ALL_NAV, services: false, events: false },
    );
    expect(screen.getByTestId("vendor-home-module-wholesale")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Add a wholesale listing" })).toHaveAttribute(
      "href",
      "/en/listings/new#wholesale",
    );
  });

  it("sends a vendor with wholesale listings to the filtered list", () => {
    renderModules(
      {
        counts: { products: 0, services: null, events: null, wholesale: 2 },
        kycCapabilities: { wholesale: true, organiseEvents: false },
      },
      { ...ALL_NAV, services: false, events: false },
    );
    expect(
      screen
        .getByTestId("vendor-home-module-wholesale")
        .querySelector('a[href="/en/listings?wholesale=1"]'),
    ).not.toBeNull();
  });

  it("shows events when events_live and organise_events are on", () => {
    renderModules(
      {
        counts: { products: 0, services: null, events: 0, wholesale: null },
        kycCapabilities: { wholesale: false, organiseEvents: true },
      },
      { ...ALL_NAV, services: false, events: true },
    );
    expect(screen.getByTestId("vendor-home-module-events")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Create your first event" })).toHaveAttribute(
      "href",
      "/en/events/new",
    );
  });

  it("shows services when services_live is on", () => {
    renderModules(
      { counts: { products: 0, services: 0, events: null, wholesale: null } },
      { ...ALL_NAV, services: true, events: false },
    );
    expect(screen.getByTestId("vendor-home-module-services")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Add your first service" })).toHaveAttribute(
      "href",
      "/en/services/new",
    );
  });
});
