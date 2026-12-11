"use client";

import Image from "next/image";

type BrandLogoProps = {
  appName: string;
  /** Compact for sticky header; default keeps wordmark readable. */
  compact?: boolean;
  className?: string;
};

/**
 * Public brand lockup: the glass pinwheel mark (`public/brand/`) followed by the
 * app name as live text, so the wordmark always reads "Convergeo" (the public
 * brand; Convergeo is only the company name) and follows light/dark themes
 * without blend-mode tricks. The app name comes from i18n (`common.app.name`).
 */
export function BrandLogo({ appName, compact = false, className }: BrandLogoProps) {
  const markSize = compact ? 24 : 28;

  return (
    <span
      className={["inline-flex items-center gap-2", className].filter(Boolean).join(" ")}
      data-testid="brand-logo"
    >
      <Image
        src="/brand/convergeo-mark.webp"
        alt=""
        width={markSize}
        height={markSize}
        priority
        aria-hidden
        className="shrink-0 object-contain"
        style={{ height: markSize, width: markSize }}
      />
      <span
        className={`font-display font-bold leading-none tracking-tight text-current ${
          compact ? "text-xl" : "text-2xl"
        }`}
      >
        {appName}
      </span>
    </span>
  );
}
