// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import VerticalProductsPreviewPage from "./page";

vi.mock("next/navigation", () => ({
  notFound: () => {
    throw new Error("NOT_FOUND");
  },
}));

const params = Promise.resolve({ locale: "en" });

afterEach(() => {
  cleanup();
  vi.unstubAllEnvs();
});

describe("vertical products demo route", () => {
  it("stays hidden unless the vertical shell demo flag is on", async () => {
    vi.stubEnv("NEXT_PUBLIC_ENABLE_VERTICAL_SHELL_DEMO", "");
    await expect(
      VerticalProductsPreviewPage({ params, searchParams: Promise.resolve({}) }),
    ).rejects.toThrow("NOT_FOUND");
  });

  it("renders v2 chrome by default and v1 when chrome=v1", async () => {
    vi.stubEnv("NEXT_PUBLIC_ENABLE_VERTICAL_SHELL_DEMO", "true");

    const { unmount } = render(
      await VerticalProductsPreviewPage({ params, searchParams: Promise.resolve({}) }),
    );
    expect(screen.getByTestId("vertical-products-demo")).toHaveAttribute("data-chrome", "v2");
    expect(screen.getByTestId("vertical-chrome")).toBeInTheDocument();
    expect(screen.getByTestId("vertical-trust-strip")).toHaveTextContent(
      "You paid → Held by Convergeo → Released",
    );
    expect(screen.getByRole("button", { name: "Add to cart" })).toBeInTheDocument();
    expect(screen.getByText("Pay with Mobile Money")).toBeInTheDocument();
    unmount();

    render(
      await VerticalProductsPreviewPage({
        params,
        searchParams: Promise.resolve({ chrome: "v1" }),
      }),
    );
    expect(screen.getByTestId("vertical-products-demo")).toHaveAttribute("data-chrome", "v1");
    expect(screen.queryByTestId("vertical-chrome")).toBeNull();
  });
});
