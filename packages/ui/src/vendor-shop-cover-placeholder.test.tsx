// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { VendorShopCoverPlaceholder } from "./vendor-shop-cover-placeholder";

describe("VendorShopCoverPlaceholder", () => {
  afterEach(() => {
    cleanup();
  });

  it("exposes the label for assistive tech", () => {
    render(<VendorShopCoverPlaceholder label="Shop cover not set" />);
    expect(screen.getByRole("img", { name: "Shop cover not set" })).toBeInTheDocument();
  });
});
