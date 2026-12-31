import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { vendorTabTitle } from "../../../lib/page-title";
import { VendorPage } from "../_components/vendor-page";

import { PartnerParcelsView } from "./_components/partner-parcels-view";
import { requirePartnerADemoRoute } from "./_lib/partner-a-route";

import type { Metadata } from "next";

type PageProps = { params: Promise<{ locale: string }> };

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const vendor = await loadNamespace(locale as Locale, "vendor");
  const meta = vendor.partnerA as { meta: { title: string; description: string } };
  return {
    title: vendorTabTitle(meta.meta.title),
    description: meta.meta.description,
    robots: { index: false, follow: false },
  };
}

export default async function PartnerADemoPage({ params }: PageProps) {
  requirePartnerADemoRoute();
  const { locale } = await params;
  setRequestLocale(locale);

  return (
    <VendorPage width="full">
      <PartnerParcelsView />
    </VendorPage>
  );
}
