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

vi.mock("next-intl", async (importOriginal) => {
  const actual = await importOriginal<typeof import("next-intl")>();
  return {
    ...actual,
    useLocale: () => "en",
    useTranslations: (namespace: string) => (key: string) => {
      const root =
        namespace === "marketing.error"
          ? (marketing.error as Record<string, unknown>)
          : (marketing.about as Record<string, unknown>);
      const value = root[key];
      return typeof value === "string" ? value : key;
    },
  };
});

import AboutError from "./error";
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

describe("about route states", () => {
  it("loading shell is busy and exposes a screen-reader label", () => {
    render(<AboutLoading />);
    const root = screen.getByTestId("about-loading");
    expect(root).toHaveAttribute("aria-busy", "true");
    expect(screen.getByText(marketing.about.states.loading)).toBeInTheDocument();
  });

  it("error boundary offers retry and home navigation", () => {
    const reset = vi.fn();
    render(<AboutError reset={reset} />);
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: marketing.error.retry })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: marketing.error.home })).toHaveAttribute("href", "/en");
  });
});
