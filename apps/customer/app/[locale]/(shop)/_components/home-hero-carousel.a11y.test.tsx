// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import en from "../../../../../../packages/i18n/messages/en/catalog.json";

import { HomeHeroCarousel } from "./home-hero-carousel";

import type { ReactNode } from "react";

vi.mock("@vergeo/ui/src/media/cloudinary-image", () => ({
  CloudinaryImage: () => <span data-testid="hero-img" />,
}));
vi.mock("next/image", () => ({
  default: (props: { priority?: boolean }) => (
    <span data-testid="hero-illustration" data-priority={String(props.priority ?? false)} />
  ),
}));
vi.mock("./home-feed/ad-tracker", () => ({
  AdTracker: ({ children }: { children: ReactNode }) => <>{children}</>,
}));

afterEach(cleanup);

describe("HomeHeroCarousel a11y", () => {
  it("exposes one permanent h1 and a pause control wired to i18n", () => {
    render(
      <NextIntlClientProvider locale="en" messages={{ catalog: en }}>
        <HomeHeroCarousel locale="en" brandName="Convergeo" sponsoredSlides={[]} />
      </NextIntlClientProvider>,
    );

    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(en.home.hero.fallbackTitle);

    const pause = screen.getByTestId("hero-carousel-pause");
    expect(pause).toHaveTextContent(en.home.hero.carousel.pause);
    fireEvent.click(pause);
    expect(pause).toHaveTextContent(en.home.hero.carousel.resume);

    expect(screen.getByTestId("hero-carousel-slide-1")).toHaveAttribute("inert");
  });
});
