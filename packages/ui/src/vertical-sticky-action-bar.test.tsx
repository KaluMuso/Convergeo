// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { VerticalStickyActionBar } from "./vertical-sticky-action-bar";

afterEach(() => {
  cleanup();
});

describe("VerticalStickyActionBar", () => {
  it("uses glass bar-bottom on the chrome and opaque surface on the price well", () => {
    render(
      <VerticalStickyActionBar
        priceNgwee={99_900}
        priceAriaLabel="Price K999.00"
        actionLabel="Add to cart"
      />,
    );

    const bar = screen.getByTestId("vertical-sticky-action-bar");
    expect(bar).toHaveClass("v-glass", "v-glass--bar", "v-glass--bar-bottom");

    const priceWell = screen.getByTestId("vertical-action-price");
    expect(priceWell).toHaveClass("bg-surface");
    expect(screen.getByTestId("price-block")).toBeInTheDocument();
  });

  it("disables the primary button and exposes hint copy", () => {
    render(
      <VerticalStickyActionBar
        priceNgwee={50_000}
        priceAriaLabel="Price"
        actionLabel="Add to cart"
        actionDisabled
        actionHint="Minimum order is 10 units"
      />,
    );

    const button = screen.getByTestId("vertical-primary-action");
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(screen.getByTestId("vertical-action-hint")).toHaveTextContent("Minimum order is 10");
  });
});
