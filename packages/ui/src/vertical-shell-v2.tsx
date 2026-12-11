import { glassClass } from "./glass";
import { brandChromeSurface, VerticalChrome } from "./vertical-chrome";
import { VerticalShell, type VerticalShellProps } from "./vertical-shell";

import type { BrandTheme } from "./brand-theme";
import type { ReactNode } from "react";

export type VerticalShellV2Props = Omit<VerticalShellProps, "children"> & {
  children: ReactNode;
  title: string;
  backLabel: string;
  backHref: string;
  vendorName?: string;
  vendorMarkAria?: string;
  brandTheme?: BrandTheme | null;
  /** Escrow line under the black bar, e.g. the Convergeo hold copy. */
  trustLabel?: string;
};

function cx(...parts: Array<string | false | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

/**
 * V1 `VerticalShell` plus the v2 black glass header and vendor brand tint.
 * The brand class remaps `--primary` (light theme) so the sticky CTA picks up
 * `--brand-primary`.
 */
export function VerticalShellV2({
  children,
  actionBar,
  className,
  contentClassName,
  title,
  backLabel,
  backHref,
  vendorName,
  vendorMarkAria,
  brandTheme,
  trustLabel,
}: VerticalShellV2Props) {
  const brand = brandChromeSurface(brandTheme);
  // Inline offset: the header is fixed, and Tailwind may not emit arbitrary
  // padding that only appears inside this package.
  const style = {
    ...brand.style,
    paddingTop: "calc(3.75rem + env(safe-area-inset-top, 0px))",
  };

  return (
    <div
      className={cx("relative min-h-dvh", brand.className, className)}
      style={style}
      data-testid="vertical-shell-v2"
      data-brand-theme={brand.style ? "vendor" : undefined}
    >
      <VerticalChrome
        placement="fixed"
        title={title}
        titleAs="h1"
        backHref={backHref}
        backLabel={backLabel}
        vendorName={vendorName}
        vendorMarkAria={vendorMarkAria}
      />
      <VerticalShell contentClassName={contentClassName} actionBar={actionBar}>
        {trustLabel ? (
          <p
            className={cx(
              "m-0 rounded-lg px-3 py-2 text-center text-xs text-text",
              glassClass("strip"),
            )}
            data-testid="vertical-trust-strip"
          >
            {trustLabel}
          </p>
        ) : null}
        {children}
      </VerticalShell>
    </div>
  );
}
