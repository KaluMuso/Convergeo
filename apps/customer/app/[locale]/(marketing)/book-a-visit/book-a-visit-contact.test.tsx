// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

// Test fixture number only; the real support number comes from NEXT_PUBLIC_SUPPORT_WHATSAPP.
const config = vi.hoisted(() => ({
  phone: "+260971234567" as string | null,
}));

vi.mock("../contact/_components/config", () => ({
  getSupportEmail: () => "support@vergeo5.com",
  getSupportPhoneDisplay: () => config.phone,
  getSupportPhoneTelHref: () => (config.phone ? `tel:${config.phone}` : null),
  buildWhatsappLink: () => (config.phone ? `https://wa.me/${config.phone.replace("+", "")}` : null),
}));

import { BookAVisitContact } from "./_components/book-a-visit-contact";

const labels = {
  cta: "Book a visit",
  whatsappCta: "WhatsApp us",
  email: { label: "Email us", hint: "support@vergeo5.com" },
};

afterEach(() => {
  cleanup();
  config.phone = "+260971234567";
});

describe("BookAVisitContact", () => {
  it("shows Book a visit as the main call button, plus email, and no Facebook row", () => {
    render(<BookAVisitContact labels={labels} />);

    const main = screen.getByTestId("book-a-visit-phone");
    expect(main).toHaveAttribute("href", "tel:+260971234567");
    expect(main).toHaveTextContent("Book a visit");
    expect(screen.getByTestId("book-a-visit-whatsapp")).toHaveAttribute(
      "href",
      "https://wa.me/260971234567",
    );
    expect(screen.getByTestId("book-a-visit-email")).toHaveAttribute(
      "href",
      "mailto:support@vergeo5.com",
    );
    expect(screen.queryByTestId("book-a-visit-facebook")).toBeNull();
    expect(screen.queryByTestId("book-a-visit-facebook-missing")).toBeNull();
  });

  it("hides the call and WhatsApp buttons when the support number is not configured", () => {
    config.phone = null;
    render(<BookAVisitContact labels={labels} />);

    expect(screen.queryByTestId("book-a-visit-phone")).toBeNull();
    expect(screen.queryByTestId("book-a-visit-whatsapp")).toBeNull();
    expect(screen.getByTestId("book-a-visit-email")).toBeInTheDocument();
  });
});
