import { LinkButton } from "@vergeo/ui/src/link-button";
import Link from "next/link";

type CatalogTranslator = {
  (key: string, values?: Record<string, string | number>): string;
};

/**
 * Inverted panel CTA tokens — `variant="primary"` matches `--panel` in mono,
 * so the label disappears on `bg-panel`. Same recipe as flash-deal / hero primary.
 */
export const HOME_SELL_PANEL_CTA_CLASSES =
  "shrink-0 self-start rounded-pill border border-panel-text/80 bg-panel-text px-6 text-sm font-semibold text-panel hover:opacity-90 lg:self-center";

type HomeSellCtaProps = {
  locale: string;
  t: CatalogTranslator;
};

export function HomeSellCta({ locale, t }: HomeSellCtaProps) {
  return (
    <section
      aria-labelledby="home-sell-cta-heading"
      data-testid="home-sell-cta"
      className="flex flex-col gap-4 rounded-lg bg-panel p-6 text-panel-text shadow-2 lg:flex-row lg:items-center lg:justify-between lg:gap-8 lg:p-10"
    >
      <div className="flex flex-col gap-2 lg:max-w-2xl">
        <h2 id="home-sell-cta-heading" className="font-display text-h2 text-panel-text">
          {t("home.sellCta.title")}
        </h2>
        <p className="text-body text-panel-muted">{t("home.sellCta.body")}</p>
      </div>
      <LinkButton
        href={`/${locale}/sell`}
        variant="primary"
        className={HOME_SELL_PANEL_CTA_CLASSES}
        LinkComponent={Link}
      >
        {t("home.sellCta.cta")}
      </LinkButton>
    </section>
  );
}
