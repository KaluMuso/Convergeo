import { glassClass } from "./glass";
import { PriceBlock } from "./price-block";

import type { ReactNode } from "react";

export type VerticalServiceCardSurface = "glass" | "classic";

export type VerticalServiceCardBadge = {
  label: string;
};

export type VerticalServiceCardProps = {
  /** Glass is the V3 surface. Classic matches the solid bordered browse card. */
  surface?: VerticalServiceCardSurface;
  title: string;
  heading?: "h2" | "h3";
  href?: string;
  providerName?: string;
  providerLabel?: string;
  area?: string;
  areaLabel?: string;
  badges?: readonly VerticalServiceCardBadge[];
  /** Integer ngwee. `null` shows `quoteLabel`. Omit to hide the price row. */
  fromPriceNgwee?: number | null;
  fromPriceLabel?: string;
  quoteLabel?: string;
  freeLabel?: string;
  isFree?: boolean;
  viewLabel?: string;
  media?: ReactNode;
  children?: ReactNode;
  className?: string;
  "data-testid"?: string;
};

function cx(...parts: Array<string | false | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

const GLASS_ROOT = "overflow-hidden rounded-xl";
const CLASSIC_ROOT = "overflow-hidden rounded-lg border border-border bg-surface shadow-1";

/**
 * Browse or detail card for the services vertical.
 * Glass uses `glassClass('card')`. Classic is the solid surface the live grid uses today.
 */
export function VerticalServiceCard({
  surface = "glass",
  title,
  heading = "h3",
  href,
  providerName,
  providerLabel,
  area,
  areaLabel,
  badges,
  fromPriceNgwee,
  fromPriceLabel,
  quoteLabel,
  freeLabel,
  isFree = false,
  viewLabel,
  media,
  children,
  className,
  "data-testid": dataTestId,
}: VerticalServiceCardProps) {
  const TitleTag = heading;
  const showPrice = !isFree && typeof fromPriceNgwee === "number";
  const showQuote = !isFree && fromPriceNgwee === null && Boolean(quoteLabel);
  const showFree = isFree && Boolean(freeLabel);
  const rootClass = cx(
    "flex min-w-0 flex-col",
    surface === "glass" ? cx(glassClass("card"), GLASS_ROOT) : CLASSIC_ROOT,
    href ? "tap no-underline focus-visible:outline-none focus-visible:shadow-focusRing" : false,
    className,
  );

  const body = (
    <>
      {media ? (
        <div className="aspect-[4/3] w-full overflow-hidden bg-bg-2" aria-hidden>
          {media}
        </div>
      ) : null}
      <div className="flex flex-col gap-2 p-4">
        {badges && badges.length > 0 ? (
          <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
            {badges.map((badge) => (
              <li key={badge.label}>
                <span className="inline-flex items-center rounded-pill bg-primary-tint px-2.5 py-1 text-xs font-semibold text-primary">
                  {badge.label}
                </span>
              </li>
            ))}
          </ul>
        ) : null}
        <TitleTag
          className={cx(
            "m-0 font-display font-semibold text-display-ink",
            heading === "h2" ? "text-h3" : "line-clamp-2 text-h3",
          )}
        >
          {title}
        </TitleTag>
        {providerName ? (
          <p className="m-0 truncate text-sm text-text-2">
            {providerLabel ? <span className="sr-only">{providerLabel} </span> : null}
            {providerName}
          </p>
        ) : null}
        {area ? (
          <p className="m-0 truncate text-sm text-text-3">
            {areaLabel ? <span className="sr-only">{areaLabel} </span> : null}
            {area}
          </p>
        ) : null}
        {showFree || showPrice || showQuote ? (
          <div className="mt-1 flex flex-wrap items-baseline gap-2">
            {showFree ? (
              <p className="m-0 font-display text-body font-bold text-text">{freeLabel}</p>
            ) : null}
            {showPrice ? (
              <>
                {fromPriceLabel ? (
                  <span className="text-sm text-text-2">{fromPriceLabel}</span>
                ) : null}
                <PriceBlock ngwee={fromPriceNgwee} />
              </>
            ) : null}
            {showQuote ? <p className="m-0 text-sm font-semibold text-text">{quoteLabel}</p> : null}
          </div>
        ) : null}
        {children ? <div className="text-sm leading-relaxed text-text-2">{children}</div> : null}
        {viewLabel ? (
          <span className="mt-1 inline-flex min-h-9 items-center self-start rounded-pill bg-primary-tint px-3 text-sm font-semibold text-primary">
            {viewLabel}
          </span>
        ) : null}
      </div>
    </>
  );

  if (href) {
    return (
      <a
        href={href}
        className={rootClass}
        data-testid={dataTestId ?? "vertical-service-card"}
        data-surface={surface}
      >
        {body}
      </a>
    );
  }

  return (
    <article
      className={rootClass}
      data-testid={dataTestId ?? "vertical-service-card"}
      data-surface={surface}
    >
      {body}
    </article>
  );
}
