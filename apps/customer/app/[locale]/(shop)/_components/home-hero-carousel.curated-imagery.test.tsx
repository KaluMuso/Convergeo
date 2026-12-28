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
  it("uses plain panel for the office slide when its demo photo is withheld", () => {
    process.env.NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME = "demo";

    render(
      <NextIntlClientProvider locale="en" messages={{ catalog: en }}>
        <HomeHeroCarousel locale="en" brandName="Convergeo" />
      </NextIntlClientProvider>,
    );

    const slides = document.querySelectorAll("[data-slide]");
    const officeSlide = [...slides].find((el) => el.getAttribute("data-slide") === "office");
    expect(officeSlide).toHaveAttribute("data-has-media", "0");
    expect(officeSlide?.querySelector('[data-testid="cloudinary-slide"]')).toBeNull();

    const marketplace = [...slides].find((el) => el.getAttribute("data-slide") === "marketplace");
    expect(marketplace).toHaveAttribute("data-has-media", "1");
    expect(marketplace?.querySelector('[data-testid="brand-illustration"]')).toBeInTheDocument();

    delete process.env.NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME;
  });
});
