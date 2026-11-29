import { Badge } from "@vergeo/ui/src/badge";
import { SpotIllustration } from "@vergeo/ui/src/spot-illustrations";

import { BrowseEmptyActions, type BrowseEmptyActionLabels } from "./browse-empty-actions";

import type { PilotVerticalKind } from "../../../../../lib/pilot-verticals";

export type ComingSoonPanelLabels = {
  badge: string;
  title: string;
  body: string;
  actions: BrowseEmptyActionLabels;
};

export function ComingSoonPanel({
  locale,
  kind,
  labels,
  testId,
}: {
  locale: string;
  kind: PilotVerticalKind;
  labels: ComingSoonPanelLabels;
  testId?: string;
}) {
  const illustration = kind === "events" ? "no-results" : "no-products";

  return (
    <section
      className="flex flex-col items-center gap-3 rounded-lg border border-dashed border-border bg-surface px-4 py-8 text-center sm:py-10"
      data-testid={testId ?? `pilot-coming-soon-${kind}`}
      aria-labelledby={`pilot-coming-soon-${kind}-title`}
    >
      <div aria-hidden="true" className="w-28 text-primary">
        <SpotIllustration id={illustration} className="h-auto w-full" />
      </div>
      <Badge variant="featured" label={labels.badge} />
      <h2
        id={`pilot-coming-soon-${kind}-title`}
        className="m-0 font-display text-h3 font-bold text-display-ink"
      >
        {labels.title}
      </h2>
      <p className="m-0 max-w-md text-sm leading-relaxed text-text-2">{labels.body}</p>
      <BrowseEmptyActions locale={locale} labels={labels.actions} />
    </section>
  );
}
