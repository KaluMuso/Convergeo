import { brandThemeStyle, type BrandTheme } from "./brand-theme";
import { glassClass } from "./glass";

import type { CSSProperties } from "react";

export type VerticalChromePlacement = "fixed" | "flow";

export type VerticalChromeProps = {
  title: string;
  backLabel: string;
  backHref: string;
  /** `h1` on the full-page shell. Live pages already have a heading, so they use `p`. */
  titleAs?: "h1" | "p";
  /** `fixed` overlays the shell. `flow` sits in the page under the shop header. */
  placement?: VerticalChromePlacement;
  vendorName?: string;
  /** Accessible name for the vendor mark. Required when `vendorName` is set. */
  vendorMarkAria?: string;
  brandTheme?: BrandTheme | null;
  className?: string;
};

function cx(...parts: Array<string | false | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

/** Class + CSS variables that re-skin a subtree with the vendor brand. */
export function brandChromeSurface(theme: BrandTheme | null | undefined): {
  style?: Record<string, string>;
  className: string;
} {
  const style = brandThemeStyle(theme ?? null);
  const className = [
    style?.["--brand-primary"] ? "v-brand-primary" : "",
    style?.["--brand-accent"] ? "v-brand-accent" : "",
  ]
    .filter(Boolean)
    .join(" ");
  return { style, className };
}

function BackIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      className="h-5 w-5"
      aria-hidden
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M15 6 9 12l6 6" />
    </svg>
  );
}

/**
 * Black top bar for vertical shell v2: glass chrome classes, panel fill,
 * and a brand accent strip driven by `--brand-primary`.
 */
export function VerticalChrome({
  title,
  backLabel,
  backHref,
  titleAs = "h1",
  placement = "fixed",
  vendorName,
  vendorMarkAria,
  brandTheme,
  className,
}: VerticalChromeProps) {
  const TitleTag = titleAs === "h1" ? "h1" : "p";
  const brand = brandChromeSurface(brandTheme);
  const initial = vendorName?.trim().charAt(0).toUpperCase() ?? "";
  const barStyle: CSSProperties = {
    backgroundColor: "var(--panel)",
    color: "var(--panel-text)",
  };

  return (
    <header
      className={cx(
        placement === "fixed"
          ? "fixed inset-x-0 top-0 z-40 pt-[env(safe-area-inset-top,0px)]"
          : "relative",
        "text-panel-text",
        brand.className,
        className,
      )}
      style={brand.style}
      data-testid="vertical-chrome"
      data-placement={placement}
    >
      <div className={cx("bg-panel text-panel-text", glassClass("bar"))} style={barStyle}>
        <div
          className={cx(
            "mx-auto flex h-14 w-full items-center gap-2 px-2",
            placement === "fixed" ? "max-w-lg" : "max-w-6xl",
          )}
        >
          <a
            href={backHref}
            aria-label={backLabel}
            data-testid="vertical-chrome-back"
            className="inline-flex h-11 min-h-11 w-11 min-w-11 items-center justify-center rounded text-panel-text focus-visible:outline-none focus-visible:shadow-focusRing"
          >
            <BackIcon />
          </a>
          {initial ? (
            <span
              role="img"
              aria-label={vendorMarkAria}
              data-testid="vertical-chrome-vendor-mark"
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-sm font-semibold"
              style={{
                backgroundColor: "var(--brand-primary, var(--panel-2))",
                color: "var(--panel-text)",
              }}
            >
              {initial}
            </span>
          ) : null}
          <TitleTag className="m-0 min-w-0 flex-1 truncate text-base font-semibold text-panel-text">
            {title}
          </TitleTag>
        </div>
      </div>
      <div
        className="w-full"
        style={{
          backgroundColor: "var(--brand-primary, var(--primary))",
          height: "0.25rem",
        }}
        data-testid="vertical-chrome-accent"
        aria-hidden
      />
    </header>
  );
}
