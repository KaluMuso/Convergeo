// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render } from "@testing-library/react";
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

describe("ThemePreference accessibility", () => {
  it("names each radiogroup once via aria-labelledby, not aria-label", () => {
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

    const groups = document.querySelectorAll('[role="radiogroup"]');
    expect(groups).toHaveLength(2);
    for (const group of groups) {
      expect(group.getAttribute("aria-label")).toBeNull();
      expect(group.getAttribute("aria-labelledby")).toBeTruthy();
    }
  });
});
