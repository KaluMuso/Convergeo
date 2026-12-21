import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { SecondaryLink } from "./secondary-link";

// next/link schedules async router work on mount that can fire after the jsdom window is torn
// down ("window is not defined"). This test is about the prefetch default SecondaryLink applies,
// so stub Link with a plain anchor that exposes the prop it received.
vi.mock("next/link", () => ({
  default: ({
    prefetch,
    children,
    ...rest
  }: {
    prefetch?: boolean;
    children?: React.ReactNode;
    [key: string]: unknown;
  }) => (
    <a data-prefetch={String(prefetch)} {...rest}>
      {children}
    </a>
  ),
}));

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
    expect(link.getAttribute("data-prefetch")).toBe("false");
  });

  it("honours an explicit prefetch override", () => {
    render(
      <SecondaryLink href="/en" prefetch>
        Home
      </SecondaryLink>,
    );
    const link = screen.getByRole("link", { name: "Home" });
    expect(link.getAttribute("data-prefetch")).toBe("true");
  });
});
