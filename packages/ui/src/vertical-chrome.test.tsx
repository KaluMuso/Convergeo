// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { VerticalChrome } from "./vertical-chrome";

const source = readFileSync(
  join(dirname(fileURLToPath(import.meta.url)), "vertical-chrome.tsx"),
  "utf8",
);

afterEach(() => {
  cleanup();
});

describe("VerticalChrome", () => {
  it("paints a black glass bar, a brand accent strip, and a named back control", () => {
    render(
      <VerticalChrome
        title="Itel A70"
        backLabel="Back"
        backHref="/en"
        vendorName="Kalingalinga Electronics"
        vendorMarkAria="Shop mark for Kalingalinga Electronics"
        brandTheme={{ primary: "#C2410C", accent: "#1D4ED8" }}
      />,
    );

    const chrome = screen.getByTestId("vertical-chrome");
    expect(chrome).toHaveAttribute("data-placement", "fixed");
    expect(chrome).toHaveClass("v-brand-primary", "v-brand-accent");
    expect(chrome.style.getPropertyValue("--brand-primary")).toMatch(/^#[0-9A-F]{6}$/);

    const bar = chrome.querySelector(".v-glass");
    expect(bar).toHaveClass("v-glass", "v-glass--bar", "bg-panel", "text-panel-text");
    expect(bar).toHaveStyle({ backgroundColor: "var(--panel)" });

    const accent = screen.getByTestId("vertical-chrome-accent");
    expect(accent).toHaveStyle({
      backgroundColor: "var(--brand-primary, var(--primary))",
      height: "0.25rem",
    });

    expect(screen.getByRole("link", { name: "Back" })).toHaveAttribute("href", "/en");
    expect(screen.getByRole("heading", { level: 1, name: "Itel A70" })).toBeInTheDocument();
    expect(
      screen.getByRole("img", { name: "Shop mark for Kalingalinga Electronics" }),
    ).toHaveTextContent("K");
  });

  it("uses a paragraph title in flow placement when the page already has a heading", () => {
    render(
      <VerticalChrome
        title="Mama Chanda"
        backLabel="Back"
        backHref="/en/vendors"
        placement="flow"
        titleAs="p"
      />,
    );

    expect(screen.getByTestId("vertical-chrome")).toHaveAttribute("data-placement", "flow");
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
    expect(screen.getByText("Mama Chanda").tagName).toBe("P");
    expect(screen.queryByTestId("vertical-chrome-vendor-mark")).toBeNull();
  });

  it("takes glass from glassClass and does not invent rgba colours", () => {
    expect(source).toContain('from "./glass"');
    expect(source).toContain("glassClass(");
    expect(source).not.toMatch(/rgba?\(/);
  });
});
