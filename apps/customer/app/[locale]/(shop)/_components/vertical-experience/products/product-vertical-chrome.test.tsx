// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { ProductVerticalChrome, type VerticalChromeLabels } from "./product-vertical-chrome";

const labels: VerticalChromeLabels = {
  back: "Back",
  trustStrip: "You paid → Held by Convergeo → Released",
  vendorMarkAria: "Shop mark for {vendor}",
};

afterEach(() => {
  cleanup();
});

describe("ProductVerticalChrome", () => {
  it("renders nothing when the shell flag is off", () => {
    const { container } = render(
      <ProductVerticalChrome enabled={false} labels={labels} title="Itel A70" backHref="/en" />,
    );

    expect(container).toBeEmptyDOMElement();
    expect(screen.queryByTestId("vertical-chrome")).toBeNull();
  });

  it("renders nothing when labels are missing", () => {
    const { container } = render(
      <ProductVerticalChrome enabled labels={null} title="Itel A70" backHref="/en" />,
    );

    expect(container).toBeEmptyDOMElement();
  });

  it("adds black chrome and the escrow strip when the flag is on", () => {
    render(
      <ProductVerticalChrome
        enabled
        labels={labels}
        title="Itel A70"
        backHref="/en"
        vendorName="Kalingalinga Electronics"
      />,
    );

    expect(screen.getByTestId("product-vertical-chrome")).toBeInTheDocument();
    expect(screen.getByTestId("vertical-chrome")).toHaveAttribute("data-placement", "flow");
    expect(screen.getByTestId("vertical-chrome").querySelector(".v-glass")).toHaveClass(
      "v-glass--bar",
      "bg-panel",
    );
    expect(screen.getByRole("link", { name: "Back" })).toHaveAttribute("href", "/en");
    expect(screen.getByTestId("product-vertical-trust")).toHaveClass("v-glass", "v-glass--strip");
    expect(screen.getByTestId("product-vertical-trust")).toHaveTextContent(
      "You paid → Held by Convergeo → Released",
    );
    expect(
      screen.getByRole("img", { name: "Shop mark for Kalingalinga Electronics" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
  });
});
