// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { ComingSoonPanel } from "./coming-soon-panel";

afterEach(() => cleanup());

const labels = {
  badge: "Coming soon",
  title: "Services are coming soon",
  body: "Browse products for now.",
  actions: {
    browseCategories: "Browse categories",
    askVergeo: "Ask Vergeo5",
    becomeVendor: "Become a vendor",
  },
};

describe("ComingSoonPanel", () => {
  it("shows the badge and helpful links without booking CTAs", () => {
    render(<ComingSoonPanel locale="en" kind="services" labels={labels} />);
    expect(screen.getByTestId("pilot-coming-soon-services")).toBeInTheDocument();
    expect(screen.getByText("Coming soon")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ask Vergeo5" })).toHaveAttribute("href", "/en/ask");
    expect(screen.queryByRole("button", { name: /book/i })).not.toBeInTheDocument();
  });
});
