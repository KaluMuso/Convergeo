// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import SellLoading from "./loading";

afterEach(cleanup);

describe("sell page loading state", () => {
  it("streams a marketing-shaped skeleton without user-facing strings", () => {
    const { container } = render(<SellLoading />);
    const root = screen.getByTestId("sell-route-loading");
    expect(root).toHaveAttribute("aria-hidden", "true");
    expect(root).toHaveAttribute("id", "marketing-main");
    expect(container.textContent).toBe("");
  });
});
