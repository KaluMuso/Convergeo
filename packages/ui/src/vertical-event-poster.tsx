import { glassClass } from "./glass";

import type { ReactNode } from "react";

export type VerticalEventPosterProps = {
  title: string;
  imageAlt: string;
  /** Resolved image URL. Omit for the panel-token fallback stage. */
  imageSrc?: string | null;
  dateLabel: string;
  venueLabel?: string | null;
  dateAriaLabel: string;
  venueAriaLabel: string;
  /** Eager-load the hero (event detail LCP). */
  priority?: boolean;
  className?: string;
  status?: ReactNode;
};

function cx(...parts: Array<string | false | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

/**
 * Event detail poster hero: 4:5 image with date and venue on a glass strip.
 * Chrome uses `glassClass("strip")` and existing surface/text tokens only.
 */
export function VerticalEventPoster({
  title,
  imageAlt,
  imageSrc,
  dateLabel,
  venueLabel,
  dateAriaLabel,
  venueAriaLabel,
  priority = false,
  className,
  status,
}: VerticalEventPosterProps) {
  const src = imageSrc?.trim() ? imageSrc : null;

  return (
    <figure
      className={cx("relative isolate m-0 overflow-hidden rounded-xl bg-panel", className)}
      data-testid="vertical-event-poster"
    >
      {/* Inline 4:5 — customer Tailwind does not scan packages/ui, so aspect-[4/5] would not emit. */}
      <div
        className="relative w-full"
        style={{ aspectRatio: "4 / 5" }}
        data-testid="vertical-event-poster-frame"
      >
        {src ? (
          <img
            src={src}
            alt={imageAlt}
            width={720}
            height={900}
            decoding="async"
            loading={priority ? "eager" : "lazy"}
            fetchPriority={priority ? "high" : "auto"}
            className="absolute inset-0 h-full w-full object-cover"
            data-testid="vertical-event-poster-image"
          />
        ) : (
          <div
            className="absolute inset-0 bg-panel"
            role="img"
            aria-label={imageAlt}
            data-testid="vertical-event-poster-fallback"
          />
        )}

        <figcaption
          className={cx("absolute rounded-lg px-3 py-3", glassClass("strip"))}
          style={{ left: "0.75rem", right: "0.75rem", bottom: "0.75rem" }}
          data-testid="vertical-event-poster-strip"
        >
          {status ? <div className="mb-2">{status}</div> : null}
          <h1 className="font-display text-h2 text-display-ink">{title}</h1>
          <p className="m-0 mt-2 text-sm font-medium text-text">
            <span className="sr-only">{dateAriaLabel}: </span>
            {dateLabel}
          </p>
          {venueLabel ? (
            <p className="m-0 mt-1 text-sm text-text-2">
              <span className="sr-only">{venueAriaLabel}: </span>
              {venueLabel}
            </p>
          ) : null}
        </figcaption>
      </div>
    </figure>
  );
}
