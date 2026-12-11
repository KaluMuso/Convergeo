import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { PageHeader } from "@vergeo/ui/src/page-header";
import Link from "next/link";
import { notFound } from "next/navigation";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { fetchStorefrontConfig } from "../../../../../lib/storefront-config";
import { resolveBusinessGate, suppliesRouteAllowed } from "../../../../../lib/supplies/business-gate";
import { fetchSuppliesRows } from "../../../../../lib/supplies/fetch-supplies";
import { SuppliesBulkCalculator } from "../../_components/supplies/supplies-bulk-calculator";
import { SuppliesChrome } from "../../_components/supplies/supplies-chrome";
import { SuppliesTierTable } from "../../_components/supplies/supplies-tier-table";

import type { Metadata } from "next";

export const revalidate = 0;

type PageProps = {
  params: Promise<{ locale: string; listingId: string }>;
};

type SuppliesTranslator = (key: string, values?: Record<string, string | number>) => string;

async function getTranslator(locale: string): Promise<SuppliesTranslator> {
  const baseMessages = await getMessages();
  const suppliesMessages = await loadNamespace(locale as Locale, "supplies");
  const messages = { ...baseMessages, supplies: suppliesMessages } as AbstractIntlMessages;
  return createTranslator({
    locale,
    messages,
    namespace: "supplies",
  }) as unknown as SuppliesTranslator;
}

export async function generateMetadata(_props: PageProps): Promise<Metadata> {
  const gate = await resolveBusinessGate();
  if (!gate.eligible) {
    return { title: "Not found", robots: { index: false, follow: false } };
  }
  return { robots: { index: false, follow: false } };
}

export default async function SuppliesListingPage({ params }: PageProps) {
  const { locale, listingId } = await params;
  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const gate = await resolveBusinessGate();
  // D36: 404 before VerticalShell for anyone who is not a verified business buyer.
  if (!suppliesRouteAllowed(gate)) {
    notFound();
  }

  const [t, rows, storefront] = await Promise.all([
    getTranslator(locale),
    fetchSuppliesRows(gate.accessToken),
    fetchStorefrontConfig(),
  ]);
  const listing = rows.find((row) => row.id === listingId);
  if (!listing) {
    notFound();
  }

  const tierLabels = {
    heading: t("tierTable.heading"),
    qtyHeader: t("tierTable.qtyHeader"),
    unitHeader: t("tierTable.unitHeader"),
    each: t("tierTable.each"),
  };

  const calculatorLabels = {
    heading: t("calculator.heading"),
    qtyLabel: t("calculator.qtyLabel"),
    qtyAria: t("calculator.qtyAria"),
    unitPrice: t("calculator.unitPrice"),
    total: t("calculator.total"),
    moqError: t("calculator.moqError", { moq: listing.moq }),
    addDisabledAria: t("calculator.addDisabledAria"),
    addLabel: t("calculator.addLabel"),
  };

  return (
    <SuppliesChrome verticalShellV2={storefront.verticalShellV2}>
      <Link
        href={`/${locale}/supplies`}
        className="text-sm font-semibold text-text underline underline-offset-2"
      >
        {t("page.title")}
      </Link>
      <PageHeader title={listing.title} subtitle={t("listing.moq", { moq: listing.moq })} />
      <SuppliesTierTable tiers={listing.priceTiers} labels={tierLabels} />
      {storefront.suppliesCalculator ? (
        <SuppliesBulkCalculator
          basePriceNgwee={listing.basePriceNgwee}
          moq={listing.moq}
          priceTiers={listing.priceTiers}
          labels={calculatorLabels}
        />
      ) : null}
    </SuppliesChrome>
  );
}
