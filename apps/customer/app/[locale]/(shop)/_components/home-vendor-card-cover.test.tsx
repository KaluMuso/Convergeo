// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { HomeVendorCardCover } from "./home-vendor-card-cover";

describe("HomeVendorCardCover", () => {
  afterEach(() => {
    cleanup();
  });

  it("shows the branded placeholder when there is no banner", () => {
    render(<HomeVendorCardCover coverUrl={null} placeholderLabel="Shop cover not set" />);
    expect(screen.getByTestId("vendor-shop-cover-placeholder")).toBeInTheDocument();
  });

  it("renders an external banner URL", () => {
    render(
      <HomeVendorCardCover
        coverUrl="https://cdn.example.com/banner.jpg"
        placeholderLabel="Shop cover not set"
      />,
    );
    const img = screen.getByRole("presentation", { hidden: true });
    expect(img).toHaveAttribute("src", "https://cdn.example.com/banner.jpg");
  });
});
