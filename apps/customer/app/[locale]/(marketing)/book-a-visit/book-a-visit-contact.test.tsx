// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../contact/_components/config", () => ({
  getSupportEmail: () => "support@vergeo5.com",
  buildWhatsappLink: () => "https://wa.me/260761359005",
}));

import { BOOK_A_VISIT_PHONE_TEL } from "../../../../lib/book-a-visit";

import { BookAVisitContact } from "./_components/book-a-visit-contact";

const labels = {
  cta: "Book a visit",
  whatsappCta: "WhatsApp us",
  email: { label: "Email us", hint: "support@vergeo5.com" },
};

afterEach(cleanup);

describe("BookAVisitContact", () => {
  it("shows Book a visit as the main call button, plus email, and no Facebook row", () => {
    render(<BookAVisitContact labels={labels} />);

    const main = screen.getByTestId("book-a-visit-phone");
    expect(main).toHaveAttribute("href", BOOK_A_VISIT_PHONE_TEL);
    expect(main).toHaveTextContent("Book a visit");
    expect(screen.getByTestId("book-a-visit-whatsapp")).toHaveAttribute(
      "href",
      "https://wa.me/260761359005",
    );
    expect(screen.getByTestId("book-a-visit-email")).toHaveAttribute(
      "href",
      "mailto:support@vergeo5.com",
    );
    expect(screen.queryByTestId("book-a-visit-facebook")).toBeNull();
    expect(screen.queryByTestId("book-a-visit-facebook-missing")).toBeNull();
  });
});
