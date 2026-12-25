// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CartLineThumb } from "./cart-line-thumb";

describe("CartLineThumb", () => {
  beforeEach(() => vi.stubEnv("NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME", "demo"));
  afterEach(() => {
    cleanup();
    vi.unstubAllEnvs();
  });

  it("shows the product picture when there is one", () => {
    const { container } = render(<CartLineThumb publicId="shop/tote" />);
    expect(screen.getByTestId("cart-thumb")).toHaveAttribute("data-has-image", "true");
    expect(container.querySelector("img")).not.toBeNull();
  });

  it("shows a placeholder, not a broken image, when there is none", () => {
    for (const value of [null, undefined, "   "]) {
      const { container, unmount } = render(<CartLineThumb publicId={value} />);
      expect(screen.getByTestId("cart-thumb")).toHaveAttribute("data-has-image", "false");
      expect(container.querySelector("img")).toBeNull();
      expect(container.querySelector("svg")).not.toBeNull();
      unmount();
    }
  });
});
