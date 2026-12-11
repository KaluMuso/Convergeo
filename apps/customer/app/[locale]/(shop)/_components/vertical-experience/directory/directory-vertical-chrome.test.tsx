// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { DirectoryVerticalChrome, type VerticalChromeLabels } from "./directory-vertical-chrome";

const labels: VerticalChromeLabels = {
  back: "Back",
  trustStrip: "You paid → Held by Convergeo → Released",
  vendorMarkAria: "Shop mark for {vendor}",
};

afterEach(() => {
  cleanup();
});

describe("DirectoryVerticalChrome", () => {
  it("renders nothing when the shell flag is off", () => {
    const { container } = render(
      <DirectoryVerticalChrome
        enabled={false}
        labels={null}
        title="Mama Chanda"
        backHref="/en/vendors"
      />,
    );

    expect(container).toBeEmptyDOMElement();
    expect(screen.queryByTestId("vertical-chrome")).toBeNull();
    expect(screen.queryByTestId("directory-vertical-chrome")).toBeNull();
  });

  it("adds branded chrome without a page heading when the flag is on", () => {
    render(
      <DirectoryVerticalChrome
        enabled
        labels={labels}
        title="Mama Chanda's Kitchen"
        backHref="/en/vendors"
        vendorName="Mama Chanda's Kitchen"
        brandTheme={{ primary: "#0B5D45", accent: "#A4501C" }}
      />,
    );

    const chrome = screen.getByTestId("vertical-chrome");
    expect(chrome).toHaveClass("v-brand-primary");
    expect(chrome.style.getPropertyValue("--brand-primary")).toMatch(/^#[0-9A-F]{6}$/);
    expect(screen.getByRole("link", { name: "Back" })).toHaveAttribute("href", "/en/vendors");
    expect(screen.queryByRole("heading")).toBeNull();
    expect(screen.getByTestId("directory-vertical-trust")).toHaveTextContent("Held by Convergeo");
    expect(screen.getByTestId("vertical-chrome-accent")).toHaveStyle({
      backgroundColor: "var(--brand-primary, var(--primary))",
    });
  });
});
