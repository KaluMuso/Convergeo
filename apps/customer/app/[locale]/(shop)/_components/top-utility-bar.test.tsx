// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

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
  whatsappAria: "WhatsApp support",
  whatsappLabel: "WhatsApp",
};

describe("TopUtilityBar X link", () => {
  it("renders Facebook and Instagram when their URLs are set", () => {
    render(
      <TopUtilityBar
        locale="en"
        labels={labels}
        links={{
          phoneHref: null,
          whatsappHref: null,
          emailHref: "mailto:a@b.co",
          facebook: "https://www.facebook.com/convergeozm",
          instagram: "https://www.instagram.com/convergeozm",
        }}
      />,
    );
    expect(screen.getByLabelText("Facebook")).toBeTruthy();
    expect(screen.getByLabelText("Instagram")).toBeTruthy();
  });

  it("renders phone and WhatsApp in the contact strip when links are set", () => {
    render(
      <TopUtilityBar
        locale="en"
        labels={{ ...labels, phone: "+260971234567" }}
        links={{
          phoneHref: "tel:+260971234567",
          whatsappHref: "https://wa.me/260971234567",
          emailHref: "mailto:a@b.co",
          facebook: null,
          instagram: null,
        }}
      />,
    );
    expect(screen.getByText("+260971234567")).toBeTruthy();
    expect(screen.getByLabelText("WhatsApp support")).toHaveAttribute(
      "href",
      "https://wa.me/260971234567",
    );
  });

  it("renders no X link even when the X env var is set", () => {
    vi.stubEnv("NEXT_PUBLIC_SOCIAL_TWITTER_URL", "https://x.com/somehandle");
    render(
      <TopUtilityBar
        locale="en"
        labels={labels}
        links={{
          phoneHref: null,
          whatsappHref: null,
          emailHref: "mailto:a@b.co",
          ...getSocialLinks(),
        }}
      />,
    );
    expect(screen.queryByLabelText("X")).toBeNull();
    expect(document.querySelector('a[href*="x.com"], a[href*="twitter.com"]')).toBeNull();
    vi.unstubAllEnvs();
  });
});
