import { LinkButton } from "@vergeo/ui/src/link-button";
import { Pill } from "@vergeo/ui/src/pill";
import { tokens } from "@vergeo/ui/tokens";
import Link from "next/link";

import { bookAVisitPath } from "../../../../../lib/book-a-visit";

import { allLive, NOTHING_LIVE, type SellLive } from "./sell-live";
import { getVendorLoginUrl, getVendorPortalUrl } from "./vendor-app";

type PitchTranslator = {
  (key: string, values?: Record<string, string | number>): string;
};

type HeroProps = {
  locale: string;
  t: PitchTranslator;
  live?: SellLive;
};

const VERTICAL_KEYS = ["products", "services", "events", "supplies", "directory"] as const;

const VERTICAL_COLORS: Record<(typeof VERTICAL_KEYS)[number], string> = {
  products: tokens.colors.catHome,
  services: tokens.colors.catFitness,
  events: tokens.colors.catBeauty,
  supplies: tokens.colors.catAuto,
  directory: tokens.colors.catHealth,
};

export function Hero({ locale, t, live = NOTHING_LIVE }: HeroProps) {
  const full = allLive(live);
  const verticals = VERTICAL_KEYS.filter(
    (key) => key === "products" || key === "directory" || live[key],
  );
  const loginUrl = getVendorLoginUrl(locale);
  const portalUrl = getVendorPortalUrl(locale);

  return (
    <section
      aria-labelledby="sell-hero-heading"
      className="border-b border-border bg-bg px-4 py-10 sm:py-14"
    >
      <div className="mx-auto w-full max-w-3xl space-y-8">
        <div className="space-y-4 text-center sm:text-left">
          <p className="text-micro font-semibold uppercase tracking-wide text-primary">
            {t("hero.eyebrow")}
          </p>
          <h1 id="sell-hero-heading" className="font-display text-hero text-display-ink">
            {t("hero.headline")}{" "}
            <em className="not-italic text-primary">{t("hero.headlineEmphasis")}</em>
          </h1>
          <p className="text-body leading-relaxed text-text-2">
            {t(full ? "hero.subheadline" : "hero.subheadlineNow")}
          </p>
          <p className="text-sm text-text-3">{t("hero.freeTierNote")}</p>
        </div>

        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <LinkButton
            href={bookAVisitPath(locale)}
            variant="primary"
            size="lg"
            data-testid="vendor-hero-cta"
            LinkComponent={Link}
          >
            {t("hero.primaryCta")}
          </LinkButton>
          <LinkButton href="#commissions" variant="secondary" size="lg" LinkComponent={Link}>
            {t("hero.secondaryCta")}
          </LinkButton>
        </div>
        <p className="text-sm text-text-2">
          <a
            className="inline-flex min-h-11 items-center font-medium text-primary underline-offset-2 hover:underline"
            data-testid="vendor-signin-link"
            href={loginUrl}
          >
            {t("cta.haveAccountSignIn")}
          </a>
        </p>
        {portalUrl ? (
          <p className="text-sm text-text-2">
            <a
              className="inline-flex min-h-11 items-center font-medium text-primary underline-offset-2 hover:underline"
              data-testid="vendor-portal-link"
              href={portalUrl}
            >
              {t("hero.existingSellerCta")}
            </a>
          </p>
        ) : null}

        <div className="space-y-4">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-text-2">
            {t(full ? "valueProps.heading" : "valueProps.headingNow")}
          </h2>
          <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {verticals.map((key) => (
              <li key={key} className="rounded-lg border border-border bg-surface p-4 shadow-sm">
                <div className="mb-2">
                  <Pill color={VERTICAL_COLORS[key]} label={t(`valueProps.${key}.title`)} />
                </div>
                <p className="text-sm leading-relaxed text-text-2">
                  {t(`valueProps.${key}.description`)}
                </p>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
}
