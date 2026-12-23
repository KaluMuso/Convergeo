// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import marketing from "../../../../../../packages/i18n/messages/en/marketing.json";

vi.mock("next-intl/server", () => ({
  getMessages: vi.fn().mockResolvedValue({}),
  setRequestLocale: vi.fn(),
  getRequestConfig: (config: unknown) => config,
}));

vi.mock("@vergeo/i18n", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@vergeo/i18n")>();
  return {
    ...actual,
    loadNamespace: vi.fn().mockResolvedValue(marketing),
  };
});

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    className,
  }: {
    href: string;
    children: React.ReactNode;
    className?: string;
  }) => (
    <a href={href} className={className}>
      {children}
    </a>
  ),
}));

import AboutLoading from "./loading";
import AboutPage from "./page";

afterEach(cleanup);

describe("about page", () => {
  it("renders translated hero copy instead of message keys", async () => {
    const tree = await AboutPage({ params: Promise.resolve({ locale: "en" }) });
    render(tree);
    expect(
      screen.getByRole("heading", { level: 1, name: marketing.about.hero.headline }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: marketing.about.cta.browse })).toHaveAttribute(
      "href",
      "/en",
    );
  });
});

describe("about route loading", () => {
  it("renders an aria-hidden, string-free placeholder", () => {
    const { container } = render(<AboutLoading />);
    const root = screen.getByTestId("about-loading");
    expect(root).toHaveAttribute("aria-hidden", "true");
    expect(container.textContent).toBe("");
  });
});
