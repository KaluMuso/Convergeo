"use client";

import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";

import { glassClass } from "../glass";
import { usePrefersReducedData } from "../use-prefers-reduced-data";

const DEFAULT_AUTO_ADVANCE_MS = 5000;
const CONTROL_MIN_SIZE_PX = 44;
/** Titles longer than this step down one size on phones so they hold to two lines. */
const HERO_LONG_TITLE_CHARS = 42;

export type HeroCarouselSlide = {
  key: string;
  eyebrow?: ReactNode;
  title?: ReactNode;
  subtitle?: ReactNode;
  media?: ReactNode;
  cta?: ReactNode;
};

export type HeroCarouselLabels = {
  previous: string;
  next: string;
  slideOf: (current: number, total: number) => string;
  ariaLabel?: string;
  /** Toggle auto-advance (visible control). */
  pause?: string;
  resume?: string;
};

export type HeroCarouselProps = {
  slides: HeroCarouselSlide[];
  labels: HeroCarouselLabels;
  className?: string;
  /**
   * Stable id for the page h1. When `permanentHeading` is set, one h1 is rendered
   * outside hidden/inert slides so it stays available to assistive tech.
   */
  headingId?: string;
  /** Static home headline (not tied to the active slide). */
  permanentHeading?: ReactNode;
  autoAdvanceMs?: number;
};

function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return;
    }
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReduced(mq.matches);
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);

  return reduced;
}

function normalizeIndex(index: number, total: number): number {
  if (total <= 0) {
    return 0;
  }
  return ((index % total) + total) % total;
}

export function HeroCarousel({
  slides,
  labels,
  className,
  headingId,
  permanentHeading,
  autoAdvanceMs = DEFAULT_AUTO_ADVANCE_MS,
}: HeroCarouselProps) {
  const carouselId = useId();
  const stripRef = useRef<HTMLDivElement>(null);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [mediaLoaded, setMediaLoaded] = useState<Set<number>>(() => new Set([0]));
  const [liveMessage, setLiveMessage] = useState("");
  const [isHovered, setIsHovered] = useState(false);
  const [isFocused, setIsFocused] = useState(false);
  const [isDocumentVisible, setIsDocumentVisible] = useState(true);
  const [isOnScreen, setIsOnScreen] = useState(true);
  const [userInteracted, setUserInteracted] = useState(false);
  const [isPaused, setIsPaused] = useState(false);
  const rootRef = useRef<HTMLElement>(null);
  const prefersReducedMotion = usePrefersReducedMotion();
  const prefersReducedData = usePrefersReducedData();

  const total = slides.length;

  useEffect(() => {
    setMediaLoaded((prev) => {
      if (prev.has(currentIndex)) {
        return prev;
      }
      const next = new Set(prev);
      next.add(currentIndex);
      return next;
    });
  }, [currentIndex]);

  // Phones show the next slide's edge, so load it ahead of time (not on data saver).
  useEffect(() => {
    if (prefersReducedData || total < 2) {
      return;
    }
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return;
    }
    if (!window.matchMedia("(max-width: 47.99rem)").matches) {
      return;
    }
    // The hook above is false on the first pass, so read the data-saver signals directly.
    const conn = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection;
    if (conn?.saveData || window.matchMedia("(prefers-reduced-data: reduce)").matches) {
      return;
    }
    setMediaLoaded((prev) => {
      const nextIndex = normalizeIndex(currentIndex + 1, total);
      if (prev.has(nextIndex)) {
        return prev;
      }
      const next = new Set(prev);
      next.add(nextIndex);
      return next;
    });
  }, [currentIndex, prefersReducedData, total]);

  const canAutoAdvance =
    total > 1 && !prefersReducedMotion && !prefersReducedData && autoAdvanceMs > 0;

  const announceSlide = useCallback(
    (index: number) => {
      setLiveMessage(labels.slideOf(index + 1, total));
    },
    [labels, total],
  );

  const scrollToIndex = useCallback(
    (index: number, behavior: ScrollBehavior, announce: boolean) => {
      const normalized = normalizeIndex(index, total);
      const strip = stripRef.current;
      if (strip) {
        const slide = strip.children.item(normalized) as HTMLElement | null;
        if (slide) {
          // Scroll ONLY the strip. `scrollIntoView` also scrolls every scrollable
          // ancestor (the window), which yanked the page back to the hero on
          // each auto-advance.
          // Centre the slide: on phones neighbours peek in at both sides; on wide
          // screens the slide fills the strip so the offset is zero.
          const left = slide.offsetLeft - (strip.clientWidth - slide.offsetWidth) / 2;
          if (typeof strip.scrollTo === "function") {
            strip.scrollTo({
              left,
              behavior: prefersReducedMotion ? "auto" : behavior,
            });
          } else {
            strip.scrollLeft = left;
          }
        }
      }
      setCurrentIndex(normalized);
      if (announce) {
        announceSlide(normalized);
      }
    },
    [announceSlide, prefersReducedMotion, total],
  );

  const goPrevious = useCallback(
    (announce = true) => {
      setUserInteracted(true);
      scrollToIndex(currentIndex - 1, "smooth", announce);
    },
    [currentIndex, scrollToIndex],
  );

  const goNext = useCallback(
    (announce = true) => {
      setUserInteracted(true);
      scrollToIndex(currentIndex + 1, "smooth", announce);
    },
    [currentIndex, scrollToIndex],
  );

  const handleKeyDown = useCallback(
    (event: KeyboardEvent<HTMLDivElement>) => {
      if (event.key === "ArrowLeft") {
        event.preventDefault();
        goPrevious(true);
      }
      if (event.key === "ArrowRight") {
        event.preventDefault();
        goNext(true);
      }
    },
    [goNext, goPrevious],
  );

  const handleScroll = useCallback(() => {
    const strip = stripRef.current;
    if (!strip || strip.children.length === 0) {
      return;
    }
    const center = strip.scrollLeft + strip.clientWidth / 2;
    let closest = 0;
    let closestDistance = Number.POSITIVE_INFINITY;
    for (let i = 0; i < strip.children.length; i += 1) {
      const child = strip.children.item(i) as HTMLElement;
      const childCenter = child.offsetLeft + child.offsetWidth / 2;
      const distance = Math.abs(center - childCenter);
      if (distance < closestDistance) {
        closestDistance = distance;
        closest = i;
      }
    }
    setCurrentIndex(closest);
  }, []);

  useEffect(() => {
    if (typeof document === "undefined") {
      return;
    }
    const onVisibilityChange = () => {
      setIsDocumentVisible(document.visibilityState === "visible");
    };
    onVisibilityChange();
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => document.removeEventListener("visibilitychange", onVisibilityChange);
  }, []);

  // Pause while scrolled out of view.
  useEffect(() => {
    const root = rootRef.current;
    if (!root || typeof IntersectionObserver === "undefined") {
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        const entry = entries[0];
        if (entry) {
          setIsOnScreen(entry.isIntersecting);
        }
      },
      { threshold: 0.25 },
    );
    observer.observe(root);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (
      !canAutoAdvance ||
      isPaused ||
      isHovered ||
      isFocused ||
      !isDocumentVisible ||
      !isOnScreen ||
      userInteracted
    ) {
      return;
    }

    const timer = window.setInterval(() => {
      scrollToIndex(currentIndex + 1, "smooth", false);
    }, autoAdvanceMs);

    return () => window.clearInterval(timer);
  }, [
    autoAdvanceMs,
    canAutoAdvance,
    currentIndex,
    isDocumentVisible,
    isFocused,
    isHovered,
    isOnScreen,
    isPaused,
    scrollToIndex,
    userInteracted,
  ]);

  if (total === 0) {
    return null;
  }

  const regionLabel = labels.ariaLabel ?? labels.slideOf(currentIndex + 1, total);
  const showPauseControl = total > 1 && canAutoAdvance && labels.pause && labels.resume;

  return (
    <section
      ref={rootRef}
      className={className}
      data-testid="hero-carousel"
      // Any direct manipulation (swipe, click, key) stops auto-advance for good.
      onPointerDown={() => setUserInteracted(true)}
      role="region"
      aria-roledescription="carousel"
      aria-label={regionLabel}
      onKeyDown={handleKeyDown}
      onMouseEnter={() => setIsHovered(true)}
      onMouseLeave={() => setIsHovered(false)}
      onFocusCapture={() => setIsFocused(true)}
      onBlurCapture={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
          setIsFocused(false);
        }
      }}
      tabIndex={0}
      style={{
        position: "relative",
        overflow: "hidden",
        color: "var(--panel-text)",
        isolation: "isolate",
        background: "var(--panel)",
        // Keep slide CTAs above the absolutely positioned dot pill on narrow viewports.
        ["--hero-dots-clearance" as string]: total > 1 ? "3rem" : "0px",
      }}
    >
      {permanentHeading && headingId ? (
        <h1 id={headingId} className="sr-only">
          {permanentHeading}
        </h1>
      ) : null}
      <div
        ref={stripRef}
        onScroll={handleScroll}
        data-testid="hero-carousel-strip"
        className="v-hero__strip"
        style={{
          display: "flex",
          overflowX: "auto",
          scrollSnapType: "x mandatory",
          scrollBehavior: prefersReducedMotion ? "auto" : "smooth",
          WebkitOverflowScrolling: "touch",
          scrollbarWidth: "none",
          msOverflowStyle: "none",
        }}
      >
        {slides.map((slide, index) => {
          const isActive = index === currentIndex;
          const slideLabel = labels.slideOf(index + 1, total);
          return (
            <div
              key={`${carouselId}-${slide.key}`}
              data-testid={`hero-carousel-slide-${index}`}
              aria-label={slideLabel}
              aria-hidden={!isActive}
              inert={!isActive ? true : undefined}
              className={`v-hero__slide${isActive ? " v-hero__slide--active" : ""}`}
              style={{
                position: "relative",
                minHeight: "calc(clamp(15rem, 46vw, 30rem) + var(--hero-overlap, 0px))",
                display: "grid",
                alignItems: "end",
              }}
            >
              <div
                aria-hidden
                style={{
                  position: "absolute",
                  inset: 0,
                  overflow: "hidden",
                }}
              >
                {mediaLoaded.has(index) ? (
                  slide.media
                ) : (
                  <div
                    aria-hidden
                    style={{
                      width: "100%",
                      height: "100%",
                      background: "var(--bg-2)",
                    }}
                  />
                )}
                <div className="v-hero__slide-scrim" aria-hidden />
              </div>

              {(slide.eyebrow || slide.title || slide.subtitle || slide.cta) && (
                <div className="v-hero__content" style={{ zIndex: 1 }}>
                  {slide.eyebrow ? (
                    <p
                      data-testid={index === 0 ? "home-hero-brand" : undefined}
                      className="v-hero__brand font-display"
                    >
                      <span aria-hidden className="v-hero__brand-seal" />
                      {slide.eyebrow}
                    </p>
                  ) : null}
                  {slide.title ? (
                    <p
                      className={`v-hero__title font-display${
                        typeof slide.title === "string" &&
                        slide.title.length > HERO_LONG_TITLE_CHARS
                          ? " v-hero__title--long"
                          : ""
                      }`}
                    >
                      {slide.title}
                    </p>
                  ) : null}
                  {slide.subtitle ? <p className="v-hero__subtitle">{slide.subtitle}</p> : null}
                  {slide.cta ? (
                    <div
                      style={{
                        display: "flex",
                        flexWrap: "wrap",
                        gap: "var(--sp-2)",
                      }}
                    >
                      {slide.cta}
                    </div>
                  ) : null}
                </div>
              )}
            </div>
          );
        })}
      </div>

      <div
        aria-hidden
        data-testid="hero-carousel-fade"
        style={{
          pointerEvents: "none",
          position: "absolute",
          insetInline: 0,
          bottom: 0,
          // Fades into the PAGE background (theme token, so light and dark both work)
          // so the hero has no hard bottom edge; the next section underlaps this strip.
          height: "calc(7rem + var(--hero-overlap, 0px))",
          background:
            "linear-gradient(to top, var(--bg) 0%, color-mix(in srgb, var(--bg) 82%, transparent) 30%, transparent 100%)",
        }}
      />

      {total > 1 ? (
        <>
          {/* Soft side shading (phones): same dark edge fade as the desktop hover zones, always on. */}
          <div aria-hidden className="v-hero__edge v-hero__edge--prev" />
          <div aria-hidden className="v-hero__edge v-hero__edge--next" />
          {/* Edge hover zones replace visible arrow buttons. Still real <button>s:
              focusable, labelled, keyboard + screen-reader operable (ArrowLeft/Right
              on the region also work). Touch users swipe the strip. */}
          <button
            type="button"
            aria-label={labels.previous}
            onClick={() => goPrevious(true)}
            data-testid="hero-carousel-prev"
            className="v-hero__zone v-hero__zone--prev"
            style={{
              minHeight: `${CONTROL_MIN_SIZE_PX}px`,
              minWidth: `${CONTROL_MIN_SIZE_PX}px`,
            }}
          >
            <span aria-hidden className="v-hero__zone-chevron">
              <svg
                viewBox="0 0 24 24"
                width="32"
                height="32"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.25"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M15 5l-7 7 7 7" />
              </svg>
            </span>
          </button>
          <button
            type="button"
            aria-label={labels.next}
            onClick={() => goNext(true)}
            data-testid="hero-carousel-next"
            className="v-hero__zone v-hero__zone--next"
            style={{
              minHeight: `${CONTROL_MIN_SIZE_PX}px`,
              minWidth: `${CONTROL_MIN_SIZE_PX}px`,
            }}
          >
            <span aria-hidden className="v-hero__zone-chevron">
              <svg
                viewBox="0 0 24 24"
                width="32"
                height="32"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.25"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M9 5l7 7-7 7" />
              </svg>
            </span>
          </button>

          <div
            data-testid="hero-carousel-dots"
            style={{
              position: "absolute",
              insetInline: 0,
              bottom: "calc(var(--sp-3) + var(--hero-overlap, 0px))",
              display: "flex",
              justifyContent: "center",
              alignItems: "center",
              gap: "var(--sp-2)",
              zIndex: 3,
              pointerEvents: "none",
              flexWrap: "wrap",
              paddingInline: "var(--sp-3)",
            }}
          >
            {showPauseControl ? (
              <button
                type="button"
                data-testid="hero-carousel-pause"
                className={`v-hero__pause ${glassClass("card")}`}
                aria-pressed={isPaused}
                onClick={() => setIsPaused((paused) => !paused)}
                style={{
                  minHeight: `${CONTROL_MIN_SIZE_PX}px`,
                  minWidth: `${CONTROL_MIN_SIZE_PX}px`,
                  pointerEvents: "auto",
                }}
              >
                <svg
                  aria-hidden
                  viewBox="0 0 24 24"
                  width="20"
                  height="20"
                  fill="currentColor"
                  focusable="false"
                  data-testid="hero-carousel-pause-icon"
                >
                  {isPaused ? (
                    <path d="M8 5.5v13l11-6.5-11-6.5Z" />
                  ) : (
                    <path d="M7 5h3.5v14H7V5Zm6.5 0H17v14h-3.5V5Z" />
                  )}
                </svg>
                <span className="sr-only">{isPaused ? labels.resume : labels.pause}</span>
              </button>
            ) : null}
            <div
              className={`v-hero__dots-pill ${glassClass("card")}`}
              style={{
                display: "flex",
                gap: "var(--sp-1)",
                pointerEvents: "auto",
              }}
            >
              {slides.map((slide, index) => (
                <button
                  key={`dot-${slide.key}`}
                  type="button"
                  aria-label={labels.slideOf(index + 1, total)}
                  aria-current={index === currentIndex ? "true" : undefined}
                  onClick={() => {
                    scrollToIndex(index, "smooth", true);
                  }}
                  data-testid={`hero-carousel-dot-${index}`}
                  className="v-hero__dot"
                  style={{
                    minHeight: `${CONTROL_MIN_SIZE_PX}px`,
                    display: "inline-flex",
                    alignItems: "center",
                    justifyContent: "center",
                    border: "none",
                    background: "transparent",
                    cursor: "pointer",
                    padding: 0,
                  }}
                >
                  <span
                    aria-hidden
                    style={{
                      display: "block",
                      width: index === currentIndex ? "1.5rem" : "0.5rem",
                      height: "0.5rem",
                      borderRadius: "999px",
                      background:
                        index === currentIndex
                          ? "var(--primary)"
                          : "color-mix(in srgb, var(--text) 55%, transparent)",
                      transition: prefersReducedMotion
                        ? undefined
                        : "width var(--dur) var(--ease-std)",
                    }}
                  />
                </button>
              ))}
            </div>
          </div>

          <p className="sr-only" aria-live="polite" data-testid="hero-carousel-live">
            {liveMessage}
          </p>
        </>
      ) : null}
    </section>
  );
}
