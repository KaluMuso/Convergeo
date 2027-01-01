import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { LinkButton } from "@vergeo/ui/src/link-button";
import { PageHeader } from "@vergeo/ui/src/page-header";
import { buildCanonicalAlternates, buildLocaleCanonical } from "@vergeo/ui/src/seo/json-ld";
import { buildSocialMetadata } from "@vergeo/ui/src/seo/metadata";
import Link from "next/link";
import { notFound } from "next/navigation";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";

import { fetchPilotHideConfig } from "../../../../lib/pilot-hide-config";
import { BackToTop } from "../_components/back-to-top";
import { dealToListing, fetchDeals } from "../_components/deals-data";
import { catalogMadeToOrderLabels } from "../_components/plp/delivery-labels";
import { ListingGrid, type CatalogListing } from "../_components/plp/listing-grid";

import { DealCountdown } from "./_components/deal-countdown";
import Loading from "./skeleton";

import type { Metadata } from "next";

import { CustomerRouteShell } from "@/components/customer-route-shell";

export const revalidate = 60;

type PageProps = { params: Promise<{ locale: string }> };

async function getTranslator(locale: string) {
  const base = await getMessages();
  const catalog = await loadNamespace(locale as Locale, "catalog");
  return createTranslator({
    locale,
    messages: { ...base, catalog } as AbstractIntlMessages,
    namespace: "catalog",
  });
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const t = await getTranslator(locale);
  const title = t("deals.metaTitle");
  const description = t("deals.subtitle");
  const canonicalPath = buildLocaleCanonical(locale, "deals");
  return {
    title,
    description,
    alternates: buildCanonicalAlternates(locale, "deals"),
    ...buildSocialMetadata({
      title,
      description,
      locale,
      url: canonicalPath,
    }),
  };
}

/** Flash deals (GET /deals): image-led grid, live countdown per deal. */
export default async function DealsPage({ params }: PageProps) {
  const { locale } = await params;
  if (!LOCALES.includes(locale as Locale)) {
    notFound();
  }
  setRequestLocale(locale);
  const pilotHide = await fetchPilotHideConfig();
  if (!pilotHide.adsFlashDeals) {
    notFound();
  }
  return (
    <Suspense fallback={<Loading />}>
      <DealsContent locale={locale} />
    </Suspense>
  );
}

async function DealsContent({ locale }: { locale: string }) {
  const [t, data] = await Promise.all([getTranslator(locale), fetchDeals(48)]);
  const items = data?.items ?? [];

  const listings: CatalogListing[] = items.map(dealToListing);

  return (
    <CustomerRouteShell width="full" className="flex flex-col gap-4 pb-8">
      <PageHeader title={t("deals.title")} subtitle={t("deals.subtitle")} />

      {data === null ? (
        <EmptyState title={t("deals.unavailable")} illustration="no-products" />
      ) : items.length === 0 ? (
        <EmptyState
          title={t("deals.emptyTitle")}
          body={t("deals.emptyBody")}
          illustration="no-products"
          action={
            <LinkButton href={`/${locale}/c/all`} variant="primary" LinkComponent={Link}>
              {t("deals.browse")}
            </LinkButton>
          }
        />
      ) : (
        <>
          {/* The soonest-ending deal sets the urgency clock for the page. */}
          <ul className="m-0 flex list-none flex-wrap gap-2 p-0" aria-hidden>
            {[...items]
              .sort((a, b) => a.ends_at.localeCompare(b.ends_at))
              .slice(0, 1)
              .map((deal) => (
                <li key={deal.deal_id}>
                  <DealCountdown
                    endsAt={deal.ends_at}
                    serverTime={data.server_time}
                    template={t.raw("deals.endsIn") as string}
                    endedLabel={t("deals.ended")}
                  />
                </li>
              ))}
          </ul>
          <ListingGrid
            locale={locale}
            listings={listings}
            labels={{
              vendor: t.raw("plp.card.vendor") as string,
              noReviews: t("plp.card.noReviews"),
              reviewCount: t.raw("plp.card.reviewCount") as string,
              quickAdd: t("plp.card.quickAdd"),
              wishlist: t("plp.card.wishlist"),
              outOfStock: t("plp.card.outOfStock"),
              discount: t.raw("plp.card.discount") as string,
              madeToOrder: catalogMadeToOrderLabels((key) => t.raw(key)),
            }}
          />
          <BackToTop label={t("plp.backToTop")} />
        </>
      )}
    </CustomerRouteShell>
  );
}
