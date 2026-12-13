/** @vitest-environment jsdom */
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import {
  VerticalChromeActionBar,
  VerticalMockupBrand,
  VerticalMockupHero,
  VerticalTrustPanel,
} from "./vertical-mockup-chrome";

describe("vertical mockup chrome", () => {
  it("renders hero glass controls and counter", () => {
    render(
      <VerticalMockupHero
        imageSrc="/hero.webp"
        imageAlt="Product"
        counter="1/5"
        onBack={vi.fn()}
        onShare={vi.fn()}
      />,
    );
    expect(screen.getByLabelText("Back")).toBeTruthy();
    expect(screen.getByLabelText("Share")).toBeTruthy();
    expect(screen.getByText("1/5")).toBeTruthy();
  });

  it("applies brand class when theme primary is set", () => {
    const { container } = render(
      <VerticalMockupBrand brand={{ primary: "#0B7A53", accent: null }}>
        <span>child</span>
      </VerticalMockupBrand>,
    );
    expect(container.firstElementChild?.className).toContain("v-brand-primary");
  });

  it("renders trust panel with guard note", () => {
    render(
      <VerticalTrustPanel
        title="You paid → Held by Convergeo → Released"
        guardNote="Pilot checkout is COD-only."
      />,
    );
    expect(screen.getByTestId("vertical-trust-guard").textContent).toContain("Pilot");
  });

  it("renders chrome action bar primary CTA", () => {
    render(
      <VerticalChromeActionBar summary="K2,390" primaryLabel="Add to cart" onPrimary={vi.fn()} />,
    );
    expect(screen.getByTestId("vertical-chrome-primary").textContent).toBe("Add to cart");
  });
});
