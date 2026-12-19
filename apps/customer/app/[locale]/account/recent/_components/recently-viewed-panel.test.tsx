// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

const clear = vi.fn();
const remove = vi.fn();

vi.mock("../../../(shop)/_components/recently-viewed/use-recently-viewed", () => ({
  useRecentlyViewed: () => ({
    hydrated: true,
    entries: [{ slug: "demo-phone", name: "Demo phone", viewedAt: 1 }],
    clear,
    remove,
  }),
}));

import { RecentlyViewedPanel } from "./recently-viewed-panel";

const labels = {
  title: "Recently viewed",
  description: "On this device only.",
  privacyNote: "Private to you.",
  emptyTitle: "Nothing here",
  emptyBody: "Browse products",
  browseCta: "Browse",
  clear: "Clear all",
  clearing: "Clearing",
  loading: "Loading",
  remove: "Remove",
  removeLabel: "Remove {name}",
  viewProduct: "View",
};

afterEach(() => {
  cleanup();
});

describe("RecentlyViewedPanel", () => {
  it("exposes accessible remove control with 44px target", () => {
    render(
      <NextIntlClientProvider locale="en" messages={{}}>
        <RecentlyViewedPanel locale="en" labels={labels} />
      </NextIntlClientProvider>,
    );
    const removeBtn = screen.getByRole("button", { name: "Remove Demo phone" });
    expect(removeBtn.className).toMatch(/min-h-11/);
    expect(removeBtn.className).toMatch(/focus-visible:shadow-focusRing/);
  });
});
