// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { render } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";

import en from "../../../../../../packages/i18n/messages/en/catalog.json";

import { HomeHeroCarousel } from "./home-hero-carousel";

import type { ReactNode } from "react";

vi.mock("@vergeo/ui/src/media/cloudinary-image", () => ({
  CloudinaryImage: ({ publicId }: { publicId: string }) => (
    <span data-testid="cloudinary-slide">{publicId}</span>
  ),
}));
vi.mock("next/image", () => ({
  default: () => <span data-testid="brand-illustration" />,
}));
vi.mock("@vergeo/ui/src/merch/hero-carousel", () => ({
  HeroCarousel: ({ slides }: { slides: { key: string; media?: ReactNode }[] }) => (
    <ul>
      {slides.map((slide) => (
        <li key={slide.key} data-slide={slide.key} data-has-media={slide.media ? "1" : "0"}>
          {slide.media}
        </li>
      ))}
    </ul>
  ),
}));
vi.mock("./home-feed/ad-tracker", () => ({
  AdTracker: ({ children }: { children: ReactNode }) => <>{children}</>,
}));

describe("HomeHeroCarousel curated slide media", () => {
  it("keeps illustrations on alwaysShown slides but plain panel on withheld office art", () => {
    process.env.NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME = "demo";

    render(
      <NextIntlClientProvider locale="en" messages={{ catalog: en }}>
        <HomeHeroCarousel locale="en" brandName="Convergeo" />
      </NextIntlClientProvider>,
    );

    const slide = (key: string) =>
      [...document.querySelectorAll("[data-slide]")].find(
        (el) => el.getAttribute("data-slide") === key,
      );

    expect(slide("office")).toHaveAttribute("data-has-media", "0");
    expect(slide("office")?.querySelector('[data-testid="cloudinary-slide"]')).toBeNull();
    expect(slide("office")?.querySelector('[data-testid="brand-illustration"]')).toBeNull();

    for (const key of ["protection", "sell"] as const) {
      expect(slide(key)).toHaveAttribute("data-has-media", "1");
      expect(slide(key)?.querySelector('[data-testid="brand-illustration"]')).toBeInTheDocument();
    }

    expect(slide("marketplace")).toHaveAttribute("data-has-media", "1");
    expect(
      slide("marketplace")?.querySelector('[data-testid="brand-illustration"]'),
    ).toBeInTheDocument();

    delete process.env.NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME;
  });
});
