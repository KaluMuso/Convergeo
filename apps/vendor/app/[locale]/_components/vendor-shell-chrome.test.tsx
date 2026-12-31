// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { VendorShell } from "./vendor-shell";

import type { Root } from "react-dom/client";

let pathname = "/en";

vi.mock("next/navigation", () => ({ usePathname: () => pathname }));
vi.mock("next-intl", () => ({
  useTranslations: (namespace?: string) => (key: string) =>
    namespace === "vendor.shell" ? `shell.${key}` : key,
}));
vi.mock("next/link", () => ({ default: "a" }));
vi.mock("@vergeo/ui/src/theme-toggle", () => ({
  ThemeToggle: () => <button type="button">theme</button>,
}));
vi.mock("./business-switcher", () => ({ BusinessSwitcher: () => null }));
vi.mock("./trial-banner", () => ({ TrialBanner: () => null }));
vi.mock("./vendor-nav", () => ({ VendorNav: () => <nav data-testid="vendor-nav" /> }));
vi.mock("./vendor-notification-bell", () => ({ VendorNotificationBell: () => null }));

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const capabilities = {
  home: true,
  orders: true,
  listings: true,
  source: true,
  scan: false,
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
  payouts: false,
  disputes: true,
  intake: false,
  settings: true,
  offers: false,
  coupons: false,
  extras: false,
  partner: false,
} as const;

let root: Root | undefined;
let container: HTMLDivElement | undefined;

beforeEach(() => {
  pathname = "/en/products";
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
});

describe("VendorShell chrome", () => {
  it("renders the skip link into the main landmark", async () => {
    await act(async () => {
      root!.render(
        <VendorShell locale="en" capabilities={capabilities}>
          <p>content</p>
        </VendorShell>,
      );
    });
    const skip = container!.querySelector('a[href="#vendor-main-content"]');
    expect(skip?.textContent).toBe("shell.skipToContent");
    expect(container!.querySelector("#vendor-main-content")).not.toBeNull();
    expect(container!.querySelector("[data-testid='vendor-nav']")).not.toBeNull();
  });

  it("shows the door scanner without the shop menu", async () => {
    pathname = "/en/events/evt-1/scan";
    await act(async () => {
      root!.render(
        <VendorShell locale="en" capabilities={capabilities}>
          <p>scanner</p>
        </VendorShell>,
      );
    });
    expect(container!.textContent).toContain("scanner");
    expect(container!.querySelector("[data-testid='vendor-nav']")).toBeNull();
  });

  it("hides the theme toggle below lg via responsive utility", async () => {
    await act(async () => {
      root!.render(
        <VendorShell locale="en" capabilities={capabilities}>
          <p>content</p>
        </VendorShell>,
      );
    });
    const slot = container!.querySelector('[data-testid="vendor-theme-toggle-slot"]');
    expect(slot?.classList.contains("hidden")).toBe(true);
    expect(slot?.classList.contains("lg:inline-flex")).toBe(true);
  });
});
