import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { HomeWholesaleRail } from "./home-wholesale-rail";

const labels = { title: "Wholesale & bulk", body: "Buy in bulk.", cta: "Open a business account" };

describe("HomeWholesaleRail", () => {
  it("shows the heading and links to the business account page in the current locale", () => {
    render(<HomeWholesaleRail locale="bem" labels={labels} />);
    expect(screen.getByRole("heading", { name: "Wholesale & bulk" })).toBeTruthy();
    const link = screen.getByRole("link", { name: "Open a business account" });
    expect(link.getAttribute("href")).toBe("/bem/account/business");
  });
});
