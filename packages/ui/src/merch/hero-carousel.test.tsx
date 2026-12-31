// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { HeroCarousel } from "./hero-carousel";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const labels = {
  previous: "Previous slide",
  next: "Next slide",
  slideOf: (current: number, total: number) => `Slide ${current} of ${total}`,
  ariaLabel: "Homepage hero carousel",
  pause: "Pause",
  resume: "Resume",
};

const slides = [
  {
    key: "one",
    title: "First slide",
    media: <div data-testid="slide-media-0">Media 0</div>,
  },
  {
    key: "two",
    title: "Second slide",
    media: <div data-testid="slide-media-1">Media 1</div>,
  },
  {
    key: "three",
    title: "Third slide",
    media: <div data-testid="slide-media-2">Media 2</div>,
  },
];

function mockMatchMedia(matches: Record<string, boolean>) {
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => ({
      matches: matches[query] ?? false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  );
}

describe("HeroCarousel", () => {
  beforeEach(() => {
    mockMatchMedia({});
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      get: () => "visible",
    });
  });

  it("exposes carousel region semantics and per-slide labels", () => {
    render(<HeroCarousel slides={slides} labels={labels} />);

    expect(screen.getByTestId("hero-carousel")).toHaveAttribute("role", "region");
    expect(screen.getByTestId("hero-carousel")).toHaveAttribute("aria-roledescription", "carousel");
    expect(screen.getByTestId("hero-carousel-slide-0")).toHaveAttribute(
      "aria-label",
      "Slide 1 of 3",
    );
    expect(screen.getByTestId("hero-carousel-slide-2")).toHaveAttribute(
      "aria-label",
      "Slide 3 of 3",
    );
    expect(screen.getByTestId("hero-carousel-fade")).toBeInTheDocument();
  });

  it("loops to the next slide via controls and announces manual changes", () => {
    const stripScrollTo = vi.fn();
    HTMLElement.prototype.scrollTo = stripScrollTo as unknown as HTMLElement["scrollTo"];

    render(<HeroCarousel slides={slides} labels={labels} />);

    fireEvent.click(screen.getByTestId("hero-carousel-next"));
    expect(stripScrollTo).toHaveBeenCalled();
    expect(screen.getByTestId("hero-carousel-live")).toHaveTextContent("Slide 2 of 3");

    fireEvent.click(screen.getByTestId("hero-carousel-dot-2"));
    expect(screen.getByTestId("hero-carousel-live")).toHaveTextContent("Slide 3 of 3");
  });

  it("mounts slide media lazily: only the active slide until the carousel advances", () => {
    HTMLElement.prototype.scrollTo = vi.fn() as unknown as HTMLElement["scrollTo"];

    render(<HeroCarousel slides={slides} labels={labels} />);

    expect(screen.getByTestId("slide-media-0")).toBeTruthy();
    expect(screen.queryByTestId("slide-media-1")).toBeNull();
    expect(screen.queryByTestId("slide-media-2")).toBeNull();

    fireEvent.click(screen.getByTestId("hero-carousel-next"));
    expect(screen.getByTestId("slide-media-1")).toBeTruthy();
    expect(screen.queryByTestId("slide-media-2")).toBeNull();

    // Once loaded, media stays mounted when the carousel moves on.
    fireEvent.click(screen.getByTestId("hero-carousel-dot-2"));
    expect(screen.getByTestId("slide-media-0")).toBeTruthy();
    expect(screen.getByTestId("slide-media-2")).toBeTruthy();
  });

  it("scrolls only the strip, never the window (no jump back to the hero)", () => {
    const stripScrollTo = vi.fn();
    HTMLElement.prototype.scrollTo = stripScrollTo as unknown as HTMLElement["scrollTo"];
    const windowScroll = vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
    const intoView = vi.fn();
    HTMLElement.prototype.scrollIntoView = intoView;

    render(<HeroCarousel slides={slides} labels={labels} />);
    fireEvent.click(screen.getByTestId("hero-carousel-next"));

    expect(stripScrollTo).toHaveBeenCalled();
    expect(intoView).not.toHaveBeenCalled();
    expect(windowScroll).not.toHaveBeenCalled();
    windowScroll.mockRestore();
  });

  it("supports arrow-key navigation", () => {
    const stripScrollTo = vi.fn();
    HTMLElement.prototype.scrollTo = stripScrollTo as unknown as HTMLElement["scrollTo"];

    render(<HeroCarousel slides={slides} labels={labels} />);

    fireEvent.keyDown(screen.getByTestId("hero-carousel"), { key: "ArrowRight" });
    expect(stripScrollTo).toHaveBeenCalled();
    expect(screen.getByTestId("hero-carousel-live")).toHaveTextContent("Slide 2 of 3");
  });

  it("auto-advances on an interval unless reduced motion is preferred", () => {
    vi.useFakeTimers();
    const stripScrollTo = vi.fn();
    HTMLElement.prototype.scrollTo = stripScrollTo as unknown as HTMLElement["scrollTo"];

    render(<HeroCarousel slides={slides} labels={labels} autoAdvanceMs={1000} />);

    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(stripScrollTo).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("hero-carousel-live")).toHaveTextContent("");
  });

  it("does not auto-advance when prefers-reduced-motion is set", () => {
    vi.useFakeTimers();
    mockMatchMedia({ "(prefers-reduced-motion: reduce)": true });
    const stripScrollTo = vi.fn();
    HTMLElement.prototype.scrollTo = stripScrollTo as unknown as HTMLElement["scrollTo"];

    render(<HeroCarousel slides={slides} labels={labels} autoAdvanceMs={1000} />);

    act(() => {
      vi.advanceTimersByTime(3000);
    });
    expect(stripScrollTo).not.toHaveBeenCalled();
  });

  it("pauses auto-advance while hovered", () => {
    vi.useFakeTimers();
    const stripScrollTo = vi.fn();
    HTMLElement.prototype.scrollTo = stripScrollTo as unknown as HTMLElement["scrollTo"];

    const { getByTestId } = render(
      <HeroCarousel slides={slides} labels={labels} autoAdvanceMs={1000} />,
    );
    fireEvent.mouseEnter(getByTestId("hero-carousel"));

    act(() => {
      vi.advanceTimersByTime(3000);
    });
    expect(stripScrollTo).not.toHaveBeenCalled();
  });

  it("renders prev/next controls with at least 44px hit targets", () => {
    render(<HeroCarousel slides={slides} labels={labels} />);

    expect(screen.getByTestId("hero-carousel-prev")).toHaveStyle({ minHeight: "44px" });
    expect(screen.getByTestId("hero-carousel-next")).toHaveStyle({ minWidth: "44px" });
  });

  it("gives carousel pagination dots 44px tap targets on phones", () => {
    mockMatchMedia({ "(max-width: 47.99rem)": true });
    render(<HeroCarousel slides={slides} labels={labels} />);

    for (let index = 0; index < slides.length; index += 1) {
      const dot = screen.getByTestId(`hero-carousel-dot-${index}`);
      expect(dot).toHaveStyle({ minHeight: "44px" });
      expect(dot).toHaveClass("v-hero__dot");
    }
  });

  it("does not set inline align-items on the pagination row", () => {
    render(<HeroCarousel slides={slides} labels={labels} autoAdvanceMs={1000} />);
    const pagination = screen.getByTestId("hero-carousel-dots");
    expect(pagination.style.alignItems).toBe("");
  });

  it("fits eight pagination dots on phones with flex-shrink before dropping below 44px width", () => {
    mockMatchMedia({ "(max-width: 47.99rem)": true });
    const eight = Array.from({ length: 8 }, (_, index) => ({
      key: `slide-${index}`,
      title: `Slide ${index + 1}`,
      media: <div data-testid={`slide-media-${index}`} />,
    }));
    render(<HeroCarousel slides={eight} labels={labels} autoAdvanceMs={1000} />);

    expect(screen.getAllByTestId(/^hero-carousel-dot-/)).toHaveLength(8);
    expect(screen.getByTestId("hero-carousel-pause")).toBeInTheDocument();

    const css = readFileSync(join(__dirname, "../styles/base.css"), "utf8");
    expect(css).toMatch(/flex:\s*0 1 44px/);
    expect(css).toMatch(/min-width:\s*24px/);
    expect(css).toMatch(/\.v-hero__pagination \.v-hero__pause[\s\S]*top:\s*var\(--sp-3\)/);

    for (let index = 0; index < eight.length; index += 1) {
      expect(screen.getByTestId(`hero-carousel-dot-${index}`)).toHaveStyle({
        minHeight: "44px",
      });
    }
  });

  it("uses invisible edge zones (not visible arrow buttons) that stay focusable and labelled", () => {
    render(<HeroCarousel slides={slides} labels={labels} />);

    const prev = screen.getByTestId("hero-carousel-prev");
    const next = screen.getByTestId("hero-carousel-next");
    expect(prev).toHaveClass("v-hero__zone", "v-hero__zone--prev");
    expect(next).toHaveClass("v-hero__zone", "v-hero__zone--next");
    expect(prev).toHaveAccessibleName("Previous slide");
    expect(next).toHaveAccessibleName("Next slide");
    // Not removed from the tab order or the a11y tree.
    expect(prev).not.toHaveAttribute("tabindex", "-1");
    expect(prev).not.toHaveAttribute("aria-hidden");
    // The visible glyph is decorative.
    expect(prev.querySelector('[aria-hidden="true"]')).not.toBeNull();
  });

  it("fades its bottom into the page background token", () => {
    render(<HeroCarousel slides={slides} labels={labels} />);
    const fade = screen.getByTestId("hero-carousel-fade");
    expect(fade.style.background).toContain("var(--bg)");
    expect(fade.style.background).not.toContain("var(--panel)");
  });

  it("supports ArrowLeft/ArrowRight on the region", () => {
    HTMLElement.prototype.scrollTo = vi.fn() as unknown as HTMLElement["scrollTo"];
    render(<HeroCarousel slides={slides} labels={labels} />);
    fireEvent.keyDown(screen.getByTestId("hero-carousel"), { key: "ArrowRight" });
    expect(screen.getByTestId("hero-carousel-live")).toHaveTextContent("Slide 2 of 3");
    fireEvent.keyDown(screen.getByTestId("hero-carousel"), { key: "ArrowLeft" });
    expect(screen.getByTestId("hero-carousel-live")).toHaveTextContent("Slide 1 of 3");
  });

  it("marks inactive slides inert", () => {
    render(<HeroCarousel slides={slides} labels={labels} />);
    expect(screen.getByTestId("hero-carousel-slide-0")).not.toHaveAttribute("inert");
    expect(screen.getByTestId("hero-carousel-slide-1")).toHaveAttribute("inert");
    expect(screen.getByTestId("hero-carousel-slide-2")).toHaveAttribute("inert");
  });

  it("renders a single permanent h1 outside hidden slides", () => {
    render(
      <HeroCarousel
        slides={slides}
        labels={labels}
        headingId="page-hero-heading"
        permanentHeading="Shop across Zambia"
      />,
    );
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    const heading = screen.getByRole("heading", { level: 1 });
    expect(heading).toHaveAttribute("id", "page-hero-heading");
    expect(heading).toHaveTextContent("Shop across Zambia");
    expect(heading).toHaveClass("sr-only");
    expect(screen.getByTestId("hero-carousel-slide-0").querySelector("h1")).toBeNull();
  });

  it("pause control stops and resumes auto-advance", () => {
    vi.useFakeTimers();
    const stripScrollTo = vi.fn();
    HTMLElement.prototype.scrollTo = stripScrollTo as unknown as HTMLElement["scrollTo"];

    render(<HeroCarousel slides={slides} labels={labels} autoAdvanceMs={1000} />);

    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(stripScrollTo).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByTestId("hero-carousel-pause"));
    expect(screen.getByTestId("hero-carousel-pause")).toHaveTextContent("Resume");
    stripScrollTo.mockClear();

    act(() => {
      vi.advanceTimersByTime(3000);
    });
    expect(stripScrollTo).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("hero-carousel-pause"));
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(stripScrollTo).toHaveBeenCalledTimes(1);
  });

  it("shows the pause control as a small icon with a screen reader label and a 44px target", () => {
    render(<HeroCarousel slides={slides} labels={labels} autoAdvanceMs={1000} />);
    const pause = screen.getByTestId("hero-carousel-pause");
    expect(pause.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
    expect(pause).toHaveAccessibleName("Pause");
    expect(pause.style.minWidth).toBe("44px");
    expect(pause.style.minHeight).toBe("44px");
  });

  it("keeps the pause button outside the bottom dot pill on narrow viewports", () => {
    mockMatchMedia({ "(max-width: 47.99rem)": true });
    render(<HeroCarousel slides={slides} labels={labels} autoAdvanceMs={1000} />);
    const dotsRow = screen.getByTestId("hero-carousel-dots");
    expect(dotsRow).toHaveClass("v-hero__pagination");
    const pill = dotsRow.querySelector(".v-hero__dots-pill");
    expect(pill?.contains(screen.getByTestId("hero-carousel-pause"))).toBe(false);
  });

  it("steps long headlines down one size so they hold two lines on phones", () => {
    const long = "Shiteni ifintu ku bashitisha ba mu Lusaka abacetekelwa";
    render(
      <HeroCarousel
        slides={[{ ...slides[0]!, title: long }, ...slides.slice(1)]}
        labels={labels}
      />,
    );
    expect(screen.getByText(long)).toHaveClass("v-hero__title--long");
    expect(screen.getByText(slides[1]!.title as string)).not.toHaveClass("v-hero__title--long");
  });

  it("preloads the next slide's media on phones", () => {
    mockMatchMedia({ "(max-width: 47.99rem)": true });
    render(<HeroCarousel slides={slides} labels={labels} />);
    expect(screen.getByTestId("slide-media-1")).toBeInTheDocument();
    expect(screen.queryByTestId("slide-media-2")).not.toBeInTheDocument();
  });

  it("does not preload the next slide on phones with data saver", () => {
    mockMatchMedia({ "(max-width: 47.99rem)": true, "(prefers-reduced-data: reduce)": true });
    render(<HeroCarousel slides={slides} labels={labels} />);
    expect(screen.queryByTestId("slide-media-1")).not.toBeInTheDocument();
  });

  it("does not preload the next slide on wide screens", () => {
    mockMatchMedia({});
    render(<HeroCarousel slides={slides} labels={labels} />);
    expect(screen.queryByTestId("slide-media-1")).not.toBeInTheDocument();
  });
});
