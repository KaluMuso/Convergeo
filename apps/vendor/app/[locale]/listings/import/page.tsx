import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { notFound } from "next/navigation";
import { setRequestLocale } from "next-intl/server";

import { vendorTabTitle } from "../../../../lib/page-title";
import { fetchPilotHideConfig } from "../../../../lib/pilot-hide-config";
import { VendorPage } from "../../_components/vendor-page";

import { ImportFlow } from "./_components/import-flow";

import type { Metadata } from "next";

type PageProps = {
  params: Promise<{ locale: string }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const vendorMessages = await loadNamespace(locale as Locale, "vendor");
  const listings = vendorMessages.listings as {
    import: { meta: { title: string; description: string } };
  };
  return {
    title: vendorTabTitle(listings.import.meta.title),
    description: listings.import.meta.description,
    robots: { index: false, follow: false },
  };
}

export default async function ListingsImportPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const pilotHide = await fetchPilotHideConfig();
  if (!pilotHide.vendorImports) {
    notFound();
  }

  return (
    <VendorPage width="form">
      <ImportFlow />
    </VendorPage>
  );
}
