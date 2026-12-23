// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import legalMessages from "../../../../../../packages/i18n/messages/en/legal.json";

import { LegalRouteSkeleton } from "./_components/legal-route-skeleton";
import { LegalShell } from "./_components/legal-shell";
import LegalLoading from "./loading";

afterEach(cleanup);

describe("legal route loading states", () => {
  it("legal loading skeleton is aria-hidden and string-free", () => {
    const { container } = render(<LegalLoading />);
    const root = screen.getByTestId("legal-route-loading");
    expect(root).toHaveAttribute("aria-hidden", "true");
    expect(container.textContent).toBe("");
  });

  it("legal route skeleton accepts a custom test id", () => {
    render(<LegalRouteSkeleton testId="legal-skeleton-custom" />);
    expect(screen.getByTestId("legal-skeleton-custom")).toBeInTheDocument();
  });
});

describe("LegalShell chrome", () => {
  const sections = [
    { id: "intro", heading: "Intro", body: "Body copy." },
    { id: "contact", heading: "Contact", body: "Reach us." },
  ];

  it("renders counsel note, toc links, and main landmark", () => {
    render(
      <LegalShell
        title={legalMessages.terms.title}
        updatedLabel="Updated"
        counselNote={legalMessages.counselNote}
        tocLabel={legalMessages.onThisPage}
        sections={sections}
      />,
    );
    expect(screen.getByRole("main")).toHaveAttribute("id", "marketing-main");
    expect(screen.getByRole("note")).toHaveTextContent(/counsel/i);
    expect(screen.getByRole("navigation", { name: legalMessages.onThisPage })).toBeInTheDocument();
    const introLink = screen.getByRole("link", { name: "Intro" });
    expect(introLink).toHaveAttribute("href", "#intro");
    expect(introLink).toHaveClass("min-h-11");
  });
});
