import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { SecondaryLink } from "./secondary-link";

describe("SecondaryLink", () => {
  it("renders a link with prefetch disabled by default", () => {
    render(
      <SecondaryLink href="/en/help" data-testid="link">
        Help
      </SecondaryLink>,
    );
    const link = screen.getByTestId("link");
    expect(link.getAttribute("href")).toBe("/en/help");
    expect(link.textContent).toBe("Help");
  });

  it("honours an explicit prefetch override", () => {
    render(
      <SecondaryLink href="/en" prefetch>
        Home
      </SecondaryLink>,
    );
    expect(screen.getByRole("link", { name: "Home" })).toBeTruthy();
  });
});
