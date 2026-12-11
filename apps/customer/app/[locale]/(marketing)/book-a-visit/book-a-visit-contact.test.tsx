// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../contact/_components/config", () => ({
  getSupportEmail: () => "support@vergeo5.com",
}));

vi.mock("../contact/_components/social-links", () => ({
  getSocialLinks: vi.fn(),
}));

import { BOOK_A_VISIT_PHONE_TEL } from "../../../../lib/book-a-visit";
import { getSocialLinks } from "../contact/_components/social-links";

import { BookAVisitContact } from "./_components/book-a-visit-contact";

const labels = {
  facebook: {
    label: "Message us on Facebook",
    hint: "Opens the Convergeo Facebook page.",
    external: "(opens in a new tab)",
  },
  phone: { label: "Call us", hint: "Business hours." },
  email: { label: "Email us", hint: "We reply quickly." },
};

const mockedGetSocialLinks = vi.mocked(getSocialLinks);

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("BookAVisitContact", () => {
  it("renders Facebook, phone, and email links when the Facebook URL is configured", () => {
    mockedGetSocialLinks.mockReturnValue({
      facebook: "https://www.facebook.com/convergeozm",
      twitter: null,
      instagram: null,
    });

    render(<BookAVisitContact labels={labels} />);

    expect(screen.getByTestId("book-a-visit-facebook")).toHaveAttribute(
      "href",
      "https://www.facebook.com/convergeozm",
    );
    expect(screen.getByTestId("book-a-visit-phone")).toHaveAttribute(
      "href",
      BOOK_A_VISIT_PHONE_TEL,
    );
    expect(screen.getByTestId("book-a-visit-email")).toHaveAttribute(
      "href",
      "mailto:support@vergeo5.com",
    );
  });

  it("shows a non-link Facebook row when NEXT_PUBLIC_SOCIAL_FACEBOOK_URL is unset", () => {
    mockedGetSocialLinks.mockReturnValue({
      facebook: null,
      twitter: null,
      instagram: null,
    });

    render(<BookAVisitContact labels={labels} />);

    expect(screen.getByTestId("book-a-visit-facebook-missing")).toBeInTheDocument();
    expect(screen.queryByTestId("book-a-visit-facebook")).toBeNull();
    expect(screen.getByTestId("book-a-visit-phone")).toBeInTheDocument();
    expect(screen.getByTestId("book-a-visit-email")).toBeInTheDocument();
  });
});
