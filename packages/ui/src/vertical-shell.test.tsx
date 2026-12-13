// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { BaseCard } from "./vertical-base-card";
import { VerticalShell } from "./vertical-shell";
import { VerticalStickyActionBar } from "./vertical-sticky-action-bar";

afterEach(() => {
  cleanup();
});

describe("VerticalShell", () => {
  it("renders children and reserves space when an action bar is present", () => {
    render(
      <VerticalShell
        actionBar={
          <VerticalStickyActionBar
            priceNgwee={12_500}
            priceAriaLabel="Price"
            actionLabel="Add to cart"
          />
        }
      >
        <BaseCard title="Details">Body copy</BaseCard>
      </VerticalShell>,
    );

    expect(screen.getByTestId("vertical-shell")).toBeInTheDocument();
    expect(screen.getByText("Body copy")).toBeInTheDocument();
    expect(screen.getByTestId("vertical-sticky-action-bar-slot")).toBeInTheDocument();
  });
});
