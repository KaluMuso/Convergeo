import { LinkButton } from "@vergeo/ui/src/link-button";
import Link from "next/link";

export type HomeWholesaleRailLabels = {
  title: string;
  body: string;
  cta: string;
  accountLink?: string;
};

type HomeWholesaleRailProps = {
  locale: string;
  labels: HomeWholesaleRailLabels;
  /** Primary destination — supplies browse for verified buyers, business apply otherwise. */
  ctaHref: string;
  /** Optional secondary link (e.g. business account when browsing supplies). */
  accountHref?: string;
};

/**
 * "Wholesale & bulk" entry on the home page. Rendered only when the `business_buyers`
 * pilot-hide flag is ON (the caller decides).
 */
export function HomeWholesaleRail({
  locale,
  labels,
  ctaHref,
  accountHref,
}: HomeWholesaleRailProps) {
  const businessHref = accountHref ?? `/${locale}/account/business`;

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
      <div className="flex shrink-0 flex-col items-start gap-2 lg:items-end">
        <LinkButton
          href={ctaHref}
          variant="secondary"
          className="self-start rounded-pill px-6 text-sm font-semibold lg:self-center"
          LinkComponent={Link}
        >
          {labels.cta}
        </LinkButton>
        {accountHref && labels.accountLink ? (
          <Link
            href={businessHref}
            className="text-sm font-medium text-accent underline-offset-2 hover:underline"
          >
            {labels.accountLink}
          </Link>
        ) : null}
      </div>
    </section>
  );
}
