// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({ pathname: "/en/search" }));

vi.mock("next/navigation", () => ({
  usePathname: () => nav.pathname,
}));

import { TopUtilityBar } from "./top-utility-bar";

const labels = {
  ariaLabel: "Site utility bar",
  countryCode: "Zambia",
  localeAria: "Language",
  localeNames: { en: "English", bem: "Bemba", nya: "Nyanja", fr: "French" },
  phone: null,
  email: "support@example.com",
  socialAria: "Social",
  facebookAria: "Facebook",
  twitterAria: "X",
  instagramAria: "Instagram",
  emailAria: "Email",
};

afterEach(() => {
  cleanup();
});

describe("TopUtilityBar", () => {
  it("renders Facebook and Instagram but not X when twitter link is omitted", () => {
    render(
      <TopUtilityBar
        locale="en"
        labels={labels}
        links={{
          phoneHref: null,
          emailHref: "mailto:support@example.com",
          facebook: "https://www.facebook.com/convergeozm",
          twitter: null,
          instagram: "https://www.instagram.com/convergeozm",
        }}
      />,
    );
    expect(screen.getByRole("link", { name: "Facebook" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Instagram" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "X" })).not.toBeInTheDocument();
  });

  it("would render X when a twitter URL is supplied", () => {
    render(
      <TopUtilityBar
        locale="en"
        labels={labels}
        links={{
          phoneHref: null,
          emailHref: "mailto:support@example.com",
          facebook: null,
          twitter: "https://x.com/convergeozm",
          instagram: null,
        }}
      />,
    );
    expect(screen.getByRole("link", { name: "X" })).toBeInTheDocument();
  });
});
