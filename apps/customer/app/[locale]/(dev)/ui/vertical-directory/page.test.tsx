// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import VerticalDirectoryPreviewPage from "./page";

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

describe("vertical directory demo route", () => {
  it("stays hidden unless the vertical shell demo flag is on", async () => {
    vi.stubEnv("NEXT_PUBLIC_ENABLE_VERTICAL_SHELL_DEMO", "");
    await expect(
      VerticalDirectoryPreviewPage({ params, searchParams: Promise.resolve({}) }),
    ).rejects.toThrow("NOT_FOUND");
  });

  it("renders the contact action inside v2 chrome", async () => {
    vi.stubEnv("NEXT_PUBLIC_ENABLE_VERTICAL_SHELL_DEMO", "true");
    render(await VerticalDirectoryPreviewPage({ params, searchParams: Promise.resolve({}) }));

    expect(screen.getByTestId("vertical-directory-demo")).toHaveAttribute("data-chrome", "v2");
    expect(screen.getByRole("button", { name: "Contact" })).toBeEnabled();
    expect(screen.getByTestId("vertical-chrome-accent")).toBeInTheDocument();
    expect(screen.getByText("Kalingalinga market, Lusaka")).toBeInTheDocument();
    expect(screen.queryByText(/MoMo/)).toBeNull();
  });
});
