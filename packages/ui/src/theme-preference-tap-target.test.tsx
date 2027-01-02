// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ThemeProvider } from "./theme-provider";
import { ThemePreference } from "./theme-preference";

function mockMatchMedia(matches: boolean) {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  }));
}

afterEach(() => {
  cleanup();
  window.localStorage.clear();
});

beforeEach(() => {
  mockMatchMedia(false);
});

describe("ThemePreference accent tap targets", () => {
  it("gives each accent swatch choice at least a 44px hit target", () => {
    render(
      <ThemeProvider>
        <ThemePreference
          label="Display"
          accentLabel="Accent colour"
          lightLabel="Light"
          darkLabel="Dark"
          systemLabel="System"
        />
      </ThemeProvider>,
    );

    const accentGroup = screen.getByTestId("accent-preference");
    const choices = accentGroup.querySelectorAll("label");
    expect(choices.length).toBeGreaterThan(0);
    for (const choice of choices) {
      expect(choice).toHaveClass("min-h-11", "min-w-11");
    }
  });
});
