// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const useSession = vi.fn();

vi.mock("../../../lib/customer-session", () => ({
  useSession: (...args: unknown[]) => useSession(...args),
}));

vi.mock("../../../lib/secondary-link", () => ({
  SecondaryLink: ({ href, children }: { href: string; children: React.ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));

import { FooterDisplayPreferences } from "./footer-display-preferences";

afterEach(() => {
  cleanup();
  useSession.mockReset();
});

describe("FooterDisplayPreferences", () => {
  it("shows nothing to a visitor who is not signed in", () => {
    useSession.mockReturnValue({ session: null });
    const { container } = render(
      <FooterDisplayPreferences locale="en" label="Display preferences" />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("links to the account preferences for a signed-in visitor", () => {
    useSession.mockReturnValue({ session: { access_token: "t" } });
    render(<FooterDisplayPreferences locale="en" label="Display preferences" />);
    expect(screen.getByRole("link", { name: "Display preferences" })).toHaveAttribute(
      "href",
      "/en/account/preferences",
    );
  });
});
