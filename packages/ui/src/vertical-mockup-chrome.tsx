import type { ReactNode } from "react";

import { brandThemeStyle, type BrandTheme } from "./brand-theme";
import { glassClass } from "./glass";
import { VerticalBaseCard } from "./vertical-base-card";

export type VerticalMockupBrandProps = {
  children: ReactNode;
  /** One vendor brand colour per mockup page (CTA, avatar ring, selected chips). */
  brand?: BrandTheme | null;
  className?: string;
};

function cx(...parts: Array<string | false | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

/** Wraps a mockup screen with optional storefront brand primary override. */
export function VerticalMockupBrand({ children, brand, className }: VerticalMockupBrandProps) {
  const style = brandThemeStyle(brand ?? null);
  const brandClass = style?.["--brand-primary"] ? "v-brand-primary" : "";

  return (
    <div className={cx(brandClass, className)} style={style}>
      {children}
    </div>
  );
}

export type VerticalMockupHeroProps = {
  imageSrc: string;
  imageAlt: string;
  onBack?: () => void;
  onShare?: () => void;
  backLabel?: string;
  shareLabel?: string;
  /** e.g. "1/5" gallery counter */
  counter?: string;
  /** Top-start pill (e.g. "Services", "Verified business buyer") */
  pill?: ReactNode;
  /** Overlay avatar overlapping the sheet below */
  avatar?: ReactNode;
  /** Decorative date tile for events */
  dateTile?: { month: string; day: string };
};

const chromeButtonClass = cx(
  "inline-flex size-11 min-h-11 min-w-11 items-center justify-center rounded-full",
  glassClass("card"),
  "text-panel-text shadow-1",
  "focus-visible:outline-none focus-visible:shadow-focusRing",
);

/**
 * Full-bleed hero with glass back/share controls (mockups v2–v6).
 */
export function VerticalMockupHero({
  imageSrc,
  imageAlt,
  onBack,
  onShare,
  backLabel = "Back",
  shareLabel = "Share",
  counter,
  pill,
  avatar,
  dateTile,
}: VerticalMockupHeroProps) {
  return (
    <div className="relative w-full">
      <div className="relative aspect-[4/5] w-full max-h-[min(62vh,28rem)] overflow-hidden bg-panel-2">
        <div
          role="img"
          aria-label={imageAlt}
          className="size-full bg-cover bg-center"
          style={{ backgroundImage: `url(${imageSrc})` }}
        />
        <div
          className="pointer-events-none absolute inset-0 bg-gradient-to-b from-[color-mix(in_srgb,var(--panel)_55%,transparent)] via-transparent to-[color-mix(in_srgb,var(--panel)_35%,transparent)]"
          aria-hidden
        />
        <div className="absolute inset-x-0 top-0 flex items-start justify-between gap-2 p-4 pt-[max(1rem,env(safe-area-inset-top))]">
          <button
            type="button"
            className={chromeButtonClass}
            onClick={onBack}
            aria-label={backLabel}
          >
            <span aria-hidden>←</span>
          </button>
          <h1 className="sr-only">{imageAlt}</h1>
          {pill ? (
            <div className="flex flex-1 justify-center">{pill}</div>
          ) : (
            <span className="flex-1" aria-hidden />
          )}
          <button
            type="button"
            className={chromeButtonClass}
            onClick={onShare}
            aria-label={shareLabel}
          >
            <span aria-hidden>⤴</span>
          </button>
        </div>
        {dateTile ? (
          <div
            className="absolute bottom-6 left-4 flex min-w-[3.5rem] flex-col items-center rounded-xl bg-surface px-3 py-2 text-center shadow-2"
            data-testid="vertical-mockup-date-tile"
          >
            <span className="text-micro font-semibold uppercase tracking-wide text-text-3">
              {dateTile.month}
            </span>
            <span className="font-display text-2xl font-bold leading-none text-display-ink">
              {dateTile.day}
            </span>
          </div>
        ) : null}
        {counter ? (
          <p className="absolute bottom-4 right-4 rounded-pill bg-panel px-3 py-1 text-micro font-medium text-panel-text">
            {counter}
          </p>
        ) : null}
        {avatar ? (
          <div
            className="absolute -bottom-10 left-4 z-10"
            data-testid="vertical-mockup-hero-avatar"
          >
            {avatar}
          </div>
        ) : null}
      </div>
    </div>
  );
}

/** White rounded sheet tucked under the hero (negative margin overlap). */
export function VerticalMockupSheet({
  children,
  className,
  withAvatarOverlap,
}: {
  children: ReactNode;
  className?: string;
  /** Extra top padding when a hero avatar overlaps the sheet. */
  withAvatarOverlap?: boolean;
}) {
  return (
    <div
      className={cx(
        "relative -mt-5 rounded-t-[1.75rem] bg-bg px-4 pb-4 shadow-[0_-8px_32px_rgba(24,24,27,0.08)]",
        withAvatarOverlap ? "pt-14" : "pt-5",
        className,
      )}
      data-testid="vertical-mockup-sheet"
    >
      {children}
    </div>
  );
}

export type VerticalTrustPanelProps = {
  title: string;
  body?: string;
  /** Pilot / payment guard copy (escrow shown; checkout may still be COD-only). */
  guardNote?: string;
};

/** Black chrome trust panel used across product, event, and service mockups. */
export function VerticalTrustPanel({ title, body, guardNote }: VerticalTrustPanelProps) {
  return (
    <section
      className="rounded-xl border border-panel-border bg-panel px-4 py-4 text-panel-text"
      data-testid="vertical-trust-panel"
    >
      <p className="m-0 text-sm font-semibold leading-snug">{title}</p>
      {body ? <p className="m-0 mt-2 text-sm text-panel-muted">{body}</p> : null}
      {guardNote ? (
        <p className="m-0 mt-2 text-xs text-panel-muted" data-testid="vertical-trust-guard">
          {guardNote}
        </p>
      ) : null}
    </section>
  );
}

export type VerticalChromeActionBarProps = {
  summary: ReactNode;
  primaryLabel: string;
  onPrimary?: () => void;
  primaryDisabled?: boolean;
  secondaryLabel?: string;
  onSecondary?: () => void;
};

/** Black chrome bottom bar (mockups v2+) — distinct from glass `VerticalStickyActionBar`. */
export function VerticalChromeActionBar({
  summary,
  primaryLabel,
  onPrimary,
  primaryDisabled,
  secondaryLabel,
  onSecondary,
}: VerticalChromeActionBarProps) {
  return (
    <div
      className="pointer-events-auto fixed inset-x-0 bottom-0 z-40 border-t border-panel-border bg-panel pb-[env(safe-area-inset-bottom,0px)] text-panel-text"
      data-testid="vertical-chrome-action-bar"
    >
      <div className="mx-auto flex w-full max-w-lg items-stretch gap-3 px-4 py-3">
        <div className="flex min-w-0 flex-1 flex-col justify-center text-sm">{summary}</div>
        <div className="flex min-w-0 flex-[1.15] flex-col justify-center gap-2">
          {secondaryLabel ? (
            <button
              type="button"
              className="inline-flex h-11 min-h-11 w-full items-center justify-center rounded border border-panel-border bg-transparent px-4 text-sm font-medium text-panel-text hover:bg-panel-2 focus-visible:outline-none focus-visible:shadow-focusRing"
              onClick={onSecondary}
            >
              {secondaryLabel}
            </button>
          ) : null}
          <button
            type="button"
            className={cx(
              "inline-flex h-11 min-h-11 w-full items-center justify-center rounded px-4 text-sm font-semibold",
              "bg-primary text-[var(--primary-btn-fg)] hover:bg-[var(--primary-btn-hover)]",
              "focus-visible:outline-none focus-visible:shadow-focusRing",
              "disabled:cursor-not-allowed disabled:opacity-60",
            )}
            disabled={primaryDisabled}
            onClick={onPrimary}
            data-testid="vertical-chrome-primary"
          >
            {primaryLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

/** Re-export for convenience in mockup cards. */
export { VerticalBaseCard };
