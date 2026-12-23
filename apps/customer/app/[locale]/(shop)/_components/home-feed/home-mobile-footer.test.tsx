// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { HomeMobileFooter } from "./home-mobile-footer";

const LABELS = {
  navLabel: "Site links",
  terms: "Terms",
  returns: "Returns",
  help: "Help",
  contact: "Contact",
};

afterEach(cleanup);

describe("HomeMobileFooter", () => {
  it("renders the four legal and help links with locale-prefixed hrefs", () => {
    render(<HomeMobileFooter locale="en" labels={LABELS} />);
    expect(screen.getByRole("link", { name: "Terms" })).toHaveAttribute("href", "/en/legal/terms");
    expect(screen.getByRole("link", { name: "Returns" })).toHaveAttribute(
      "href",
      "/en/legal/returns",
    );
    expect(screen.getByRole("link", { name: "Help" })).toHaveAttribute("href", "/en/help");
    expect(screen.getByRole("link", { name: "Contact" })).toHaveAttribute("href", "/en/contact");
  });
});
