import { Badge } from "@vergeo/ui/src/badge";
import Link from "next/link";

import type { PilotVerticalKind } from "../../../../../lib/pilot-verticals";

export type ComingSoonVerticalStripLabels = {
  badge: string;
  title: string;
  body: string;
  browseProducts: string;
};

/**
 * Compact home / nav entry: labels the vertical as coming soon without faux CTAs.
 */
export function ComingSoonVerticalStrip({
  locale,
  kind,
  labels,
  viewAllHref,
  viewAllLabel,
}: {
  locale: string;
  kind: PilotVerticalKind;
  labels: ComingSoonVerticalStripLabels;
  viewAllHref: string;
  viewAllLabel: string;
}) {
  return (
    <section
      aria-labelledby={`home-coming-soon-${kind}-title`}
      className="home-rail flex flex-col gap-3 rounded-lg border border-border bg-bg-2 px-4 py-5 sm:px-6"
      data-testid={`home-coming-soon-${kind}`}
    >
      <div className="v-fab-clear flex flex-wrap items-baseline justify-between gap-2">
        <div className="flex min-w-0 flex-col gap-1 text-left">
          <Badge variant="featured" label={labels.badge} className="w-fit" />
          <h2
            id={`home-coming-soon-${kind}-title`}
            className="m-0 font-display text-h3 font-bold text-display-ink"
          >
            {labels.title}
          </h2>
        </div>
        <Link
          href={viewAllHref}
          className="-my-2 shrink-0 rounded-sm px-2 py-2 text-sm font-medium text-primary hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
        >
          {viewAllLabel}
        </Link>
      </div>
      <p className="m-0 max-w-prose text-sm text-text-2">{labels.body}</p>
      <Link
        href={`/${locale}/search`}
        className="inline-flex min-h-11 w-fit items-center justify-center rounded-pill bg-primary px-5 text-sm font-semibold text-[var(--primary-btn-fg)] transition-colors hover:bg-primary-deep focus-visible:outline-none focus-visible:shadow-focusRing"
      >
        {labels.browseProducts}
      </Link>
    </section>
  );
}
