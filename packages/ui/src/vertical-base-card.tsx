import type { ReactNode } from "react";

export type VerticalBaseCardProps = {
  title?: string;
  children: ReactNode;
  className?: string;
  "data-testid"?: string;
};

function cx(...parts: Array<string | false | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

/**
 * Bordered content card for vertical detail sections. Solid surface (not glass) so
 * body copy stays readable on 3G devices without backdrop-filter cost.
 */
export function VerticalBaseCard({
  title,
  children,
  className,
  "data-testid": dataTestId,
}: VerticalBaseCardProps) {
  return (
    <article
      data-testid={dataTestId ?? "vertical-base-card"}
      className={cx("rounded-xl border border-border bg-surface p-4 shadow-1", className)}
    >
      {title ? <h2 className="mb-2 text-h3 font-semibold text-display-ink">{title}</h2> : null}
      <div className="text-sm text-text-2">{children}</div>
    </article>
  );
}

export { VerticalBaseCard as BaseCard };
