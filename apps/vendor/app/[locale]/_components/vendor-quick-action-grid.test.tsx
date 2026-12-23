// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({
  value: { services: false, events: false, scan: true } as Record<string, boolean>,
}));

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string) => `vendor.${key}`,
}));
vi.mock("next/link", () => ({
  default: ({ children, href }: { children: React.ReactNode; href: string }) => (
    <a href={href}>{children}</a>
  ),
}));
vi.mock("./vendor-nav-capabilities-context", () => ({
  useVendorNavCapabilities: () => nav.value,
}));

import { VendorQuickActionGrid } from "./vendor-quick-action-grid";

const kyc = {} as Parameters<typeof VendorQuickActionGrid>[0]["kycCapabilities"];

afterEach(() => {
  cleanup();
});

describe("VendorQuickActionGrid scan shortcut", () => {
  it("shows Scan for a product vendor with pickup scanning even when events are off", () => {
    nav.value = { services: false, events: false, scan: true };
    render(<VendorQuickActionGrid locale="en" kycCapabilities={kyc} />);
    expect(screen.getByText("vendor.home.quickActions.scan")).toBeTruthy();
  });

  it("hides Scan when the vendor has no scan capability", () => {
    nav.value = { services: false, events: true, scan: false };
    render(<VendorQuickActionGrid locale="en" kycCapabilities={kyc} />);
    expect(screen.queryByText("vendor.home.quickActions.scan")).toBeNull();
  });

  it("keeps every quick action the same width on a phone grid", () => {
    nav.value = { services: false, events: false, scan: true };
    render(<VendorQuickActionGrid locale="en" kycCapabilities={kyc} />);
    for (const link of screen.getAllByRole("link")) {
      expect(link.className).not.toContain("col-span-2");
    }
  });
});
