import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { LinkButton } from "@vergeo/ui/src/link-button";
import { PageHeader } from "@vergeo/ui/src/page-header";
import { buildCanonicalAlternates, buildLocaleCanonical } from "@vergeo/ui/src/seo/json-ld";
import { buildSocialMetadata } from "@vergeo/ui/src/seo/metadata";
import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { fetchPilotHideConfig } from "../../../../lib/pilot-hide-config";
import { getAccountAccessToken } from "../../account/_components/account-server";
import { createBusinessApiClient } from "../../account/business/_components/business-api";
import { BackToTop } from "../_components/back-to-top";

import { fetchSuppliesCatalog } from "./_components/supplies-api";
import { SuppliesGrid } from "./_components/supplies-grid";

import type { Metadata } from "next";

import { CustomerRouteShell } from "@/components/customer-route-shell";

export const dynamic = "force-dynamic";

type PageProps = { params: Promise<{ locale: string }> };

async function getSuppliesTranslator(locale: string) {
  const base = await getMessages();
  const supplies = await loadNamespace(locale as Locale, "supplies");
  return createTranslator({
    locale,
    messages: { ...base, supplies } as AbstractIntlMessages,
    namespace: "supplies",
  });
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const t = await getSuppliesTranslator(locale);
  const title = t("meta.title");
  const description = t("meta.description");
  const canonicalPath = buildLocaleCanonical(locale, "supplies");
  return {
    title,
    description,
    alternates: buildCanonicalAlternates(locale, "supplies"),
    robots: { index: false, follow: false },
    ...buildSocialMetadata({
      title,
      description,
      locale,
      url: canonicalPath,
    }),
  };
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function SuppliesPage({ params }: PageProps) {
  const { locale } = await params;
  if (!LOCALES.includes(locale as Locale)) {
    notFound();
  }
  setRequestLocale(locale);

  const pilotHide = await fetchPilotHideConfig();
  if (!pilotHide.businessBuyers) {
    notFound();
  }

  const accessToken = await getAccountAccessToken(locale);
  const businessApi = createBusinessApiClient(() => accessToken);
  let eligible = false;
  try {
    const status = await businessApi.getStatus();
    eligible = status.eligible;
  } catch {
    eligible = false;
  }
  if (!eligible) {
    redirect(`/${locale}/account/business`);
  }

  const [t, tCatalog, catalog] = await Promise.all([
    getSuppliesTranslator(locale),
    (async () => {
      const base = await getMessages();
      const catalogMessages = await loadNamespace(locale as Locale, "catalog");
      return createTranslator({
        locale,
        messages: { ...base, catalog: catalogMessages } as AbstractIntlMessages,
        namespace: "catalog",
      });
    })(),
    fetchSuppliesCatalog(accessToken),
  ]);
  const items = catalog?.items ?? [];

  return (
    <CustomerRouteShell width="full" className="flex flex-col gap-4 pb-8">
      <PageHeader title={t("title")} subtitle={t("subtitle")} />

      {catalog === null ? (
        <EmptyState title={t("unavailable")} illustration="no-products" />
      ) : items.length === 0 ? (
        <EmptyState title={t("emptyTitle")} body={t("emptyBody")} illustration="no-products" />
      ) : (
        <SuppliesGrid
          locale={locale}
          items={items}
          labels={{
            moq: t("card.moq"),
            vendor: t.raw("card.vendor") as string,
            noReviews: tCatalog("plp.card.noReviews"),
            reviewCount: tCatalog.raw("plp.card.reviewCount") as string,
            mediaEmpty: tCatalog("plp.card.mediaEmpty"),
          }}
        />
      )}
      <BackToTop label={tCatalog("plp.backToTop")} />
    </CustomerRouteShell>
  );
}
