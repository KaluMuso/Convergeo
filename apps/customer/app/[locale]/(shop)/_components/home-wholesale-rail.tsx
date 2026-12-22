import { LinkButton } from "@vergeo/ui/src/link-button";
import Link from "next/link";

export type HomeWholesaleRailLabels = {
  title: string;
  body: string;
  cta: string;
};

type HomeWholesaleRailProps = {
  locale: string;
  labels: HomeWholesaleRailLabels;
};

/**
 * "Wholesale & bulk" entry on the home page. Rendered only when the `business_buyers`
 * pilot-hide flag is ON (the caller decides). It is an entry point, not a price list:
 * wholesale prices stay vendor-only, so this links to the business-buyer account page
 * where a buyer applies and, once verified, sees bulk terms.
 */
export function HomeWholesaleRail({ locale, labels }: HomeWholesaleRailProps) {
  return (
    <section
      id="home-rail-wholesale"
      aria-labelledby="home-rail-wholesale-heading"
      data-testid="home-wholesale-rail"
      className="flex flex-col gap-3 rounded-lg border border-border bg-surface p-5 lg:flex-row lg:items-center lg:justify-between lg:gap-8 lg:p-6"
    >
      <div className="flex flex-col gap-1 lg:max-w-2xl">
        <h2 id="home-rail-wholesale-heading" className="font-display text-h2 text-text">
          {labels.title}
        </h2>
        <p className="text-body text-text-2">{labels.body}</p>
      </div>
      <LinkButton
        href={`/${locale}/account/business`}
        variant="secondary"
        className="shrink-0 self-start rounded-pill px-6 text-sm font-semibold lg:self-center"
        LinkComponent={Link}
      >
        {labels.cta}
      </LinkButton>
    </section>
  );
}
