import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { HomeWholesaleRail } from "./home-wholesale-rail";

const labels = {
  title: "Wholesale & bulk",
  body: "Buy in bulk.",
  cta: "Open a business account",
};

describe("HomeWholesaleRail", () => {
  it("links guests and applicants to the business account page in the current locale", () => {
    render(<HomeWholesaleRail locale="bem" ctaHref="/bem/account/business" labels={labels} />);
    expect(screen.getByRole("heading", { name: "Wholesale & bulk" })).toBeTruthy();
    const link = screen.getByRole("link", { name: "Open a business account" });
    expect(link.getAttribute("href")).toBe("/bem/account/business");
  });

  it("links verified buyers to supplies with an optional account link", () => {
    render(
      <HomeWholesaleRail
        locale="en"
        ctaHref="/en/supplies"
        accountHref="/en/account/business"
        labels={{
          ...labels,
          cta: "Browse wholesale supplies",
          accountLink: "Business account",
        }}
      />,
    );
    expect(
      screen.getByRole("link", { name: "Browse wholesale supplies" }).getAttribute("href"),
    ).toBe("/en/supplies");
    expect(screen.getByRole("link", { name: "Business account" }).getAttribute("href")).toBe(
      "/en/account/business",
    );
  });
});
