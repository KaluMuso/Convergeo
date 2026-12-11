import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { getSocialLinks } from "../../(marketing)/contact/_components/social-links";

import { TopUtilityBar } from "./top-utility-bar";

vi.mock("next/navigation", () => ({ usePathname: () => "/en" }));

const labels = {
  ariaLabel: "Utility",
  countryCode: "ZM",
  localeAria: "Language",
  localeNames: { en: "English" },
  phone: null,
  email: "support@example.com",
  socialAria: "Social",
  facebookAria: "Facebook",
  instagramAria: "Instagram",
  emailAria: "Email",
};

describe("TopUtilityBar X link", () => {
  it("renders no X link even when the X env var is set", () => {
    vi.stubEnv("NEXT_PUBLIC_SOCIAL_TWITTER_URL", "https://x.com/somehandle");
    render(
      <TopUtilityBar
        locale="en"
        labels={labels}
        links={{ phoneHref: null, emailHref: "mailto:a@b.co", ...getSocialLinks() }}
      />,
    );
    expect(screen.queryByLabelText("X")).toBeNull();
    expect(document.querySelector('a[href*="x.com"], a[href*="twitter.com"]')).toBeNull();
    vi.unstubAllEnvs();
  });
});
