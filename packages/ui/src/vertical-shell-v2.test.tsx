// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { BaseCard } from "./vertical-base-card";
import { VerticalShellV2 } from "./vertical-shell-v2";
import { VerticalStickyActionBar } from "./vertical-sticky-action-bar";

const source = readFileSync(
  join(dirname(fileURLToPath(import.meta.url)), "vertical-shell-v2.tsx"),
  "utf8",
);

afterEach(() => {
  cleanup();
});

describe("VerticalShellV2", () => {
  it("wraps VerticalShell with black chrome, a glass trust strip, and brand tint", () => {
    render(
      <VerticalShellV2
        title="Itel A70"
        backLabel="Back"
        backHref="/en"
        vendorName="Kalingalinga Electronics"
        vendorMarkAria="Shop mark for Kalingalinga Electronics"
        brandTheme={{ primary: "#0B5D45", accent: "#A4501C" }}
        trustLabel="You paid → Held by Convergeo → Released"
        actionBar={
          <VerticalStickyActionBar
            priceNgwee={89_900}
            priceAriaLabel="Price"
            actionLabel="Add to cart"
          />
        }
      >
        <BaseCard title="Details">Dual SIM</BaseCard>
      </VerticalShellV2>,
    );

    const shell = screen.getByTestId("vertical-shell-v2");
    expect(shell).toHaveClass("v-brand-primary", "v-brand-accent");
    expect(shell).toHaveStyle({
      paddingTop: "calc(3.75rem + env(safe-area-inset-top, 0px))",
    });
    expect(shell).toHaveAttribute("data-brand-theme", "vendor");
    expect(screen.getByTestId("vertical-shell")).toBeInTheDocument();
    expect(screen.getByTestId("vertical-chrome")).toHaveAttribute("data-placement", "fixed");
    expect(screen.getByTestId("vertical-trust-strip")).toHaveClass("v-glass", "v-glass--strip");
    expect(screen.getByTestId("vertical-trust-strip")).toHaveTextContent(
      "You paid → Held by Convergeo → Released",
    );
    expect(screen.getByText("Dual SIM")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add to cart" })).toBeInTheDocument();
  });

  it("builds on glassClass and leaves colours to tokens", () => {
    expect(source).toContain('from "./glass"');
    expect(source).toContain('from "./vertical-shell"');
    expect(source).toContain("glassClass(");
    expect(source).not.toMatch(/rgba?\(/);
  });
});
