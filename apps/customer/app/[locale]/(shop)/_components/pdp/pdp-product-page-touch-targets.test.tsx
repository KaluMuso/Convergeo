// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PdpDetailsTabs } from "./pdp-details-tabs";

const source = (path: string): string =>
  readFileSync(fileURLToPath(new URL(path, import.meta.url)), "utf8");

const tabLabels = {
  ariaLabel: "Product details",
  overview: "Overview",
  specs: "Specs",
  reviews: "Reviews",
};

describe("PDP product page — 360px touch targets", () => {
  afterEach(() => {
    cleanup();
  });

  beforeEach(() => {
    vi.stubGlobal(
      "matchMedia",
      vi.fn().mockImplementation((query: string) => ({
        matches: query.includes("360px"),
        media: query,
        onchange: null,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      })),
    );
  });

  it("breadcrumb links are at least 44px tall without enlarging the text row", () => {
    const pdpPageSource = source("../../p/[slug]/page.tsx");
    expect(pdpPageSource).toContain("leading-[2.75rem]");
    expect(pdpPageSource).toContain("min-w-11");
  });

  it("product detail tabs are at least 44px tall", () => {
    render(
      <PdpDetailsTabs
        labels={tabLabels}
        hasOverview
        overviewPanel={<p>Overview copy</p>}
        specsPanel={<p>Spec copy</p>}
        reviewsPanel={<p>Review copy</p>}
      />,
    );

    const specsTab = screen.getByRole("tab", { name: "Specs" });
    expect(specsTab).toHaveClass("min-h-11");
  });
});
