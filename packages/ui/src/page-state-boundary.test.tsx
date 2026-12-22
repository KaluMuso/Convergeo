// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PageStateBoundary } from "./page-state-boundary";

afterEach(cleanup);

describe("PageStateBoundary", () => {
  it("renders loading skeleton inside the main landmark", () => {
    render(
      <PageStateBoundary state="loading" mainId="marketing-main" data-testid="marketing-loading" />,
    );
    const root = screen.getByTestId("marketing-loading");
    expect(root).toHaveAttribute("id", "marketing-main");
    expect(root).toHaveAttribute("aria-busy", "true");
    expect(screen.getAllByTestId("skeleton").length).toBeGreaterThan(0);
  });

  it("renders error state with retry", () => {
    const onRetry = vi.fn();
    render(
      <PageStateBoundary
        state="error"
        mainId="marketing-main"
        errorTitle="Something broke"
        errorBody="Try again."
        retryLabel="Retry"
        onRetry={onRetry}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("renders ready children", () => {
    render(
      <PageStateBoundary state="ready" mainId="marketing-main">
        <p>Ready body</p>
      </PageStateBoundary>,
    );
    expect(screen.getByText("Ready body")).toBeInTheDocument();
  });
});
