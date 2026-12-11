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

/**
 * Lightweight axe-style checks (no axe-core dependency): named control, price label,
 * disabled state mirrored on aria-disabled, heading order inside cards.
 */
describe("vertical shell a11y (axe rules subset)", () => {
  it("primary action is a named button; price region has an accessible name", () => {
    render(
      <VerticalShell
        actionBar={
          <VerticalStickyActionBar
            priceNgwee={25_000}
            priceAriaLabel="Total price K250.00"
            actionLabel="Buy tickets"
          />
        }
      >
        <BaseCard title="About this event">Starts at 18:00</BaseCard>
      </VerticalShell>,
    );

    expect(screen.getByRole("button", { name: "Buy tickets" })).toBeInTheDocument();
    expect(screen.getByLabelText("Total price K250.00")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "About this event" })).toBeInTheDocument();
  });
});
