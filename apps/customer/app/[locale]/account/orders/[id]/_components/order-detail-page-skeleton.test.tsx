// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { OrderDetailPageSkeleton } from "./order-detail-page-skeleton";

afterEach(() => {
  cleanup();
});

describe("OrderDetailPageSkeleton", () => {
  it("exposes a loading landmark and polite status for assistive tech", () => {
    render(<OrderDetailPageSkeleton loadingLabel="Loading your order…" />);

    expect(screen.getByTestId("order-detail-loading")).toHaveAttribute("aria-busy", "true");
    expect(screen.getByText("Loading your order…")).toHaveClass("sr-only");
  });
});
