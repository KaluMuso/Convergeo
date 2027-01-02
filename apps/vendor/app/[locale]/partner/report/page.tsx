import { LOCALES } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { VendorPage } from "../../_components/vendor-page";
import { PartnerReportView } from "../_components/partner-report-view";
import { requirePartnerADemoRoute } from "../_lib/partner-a-route";

type PageProps = { params: Promise<{ locale: string }> };

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function PartnerReportPage({ params }: PageProps) {
  requirePartnerADemoRoute();
  const { locale } = await params;
  setRequestLocale(locale);
  return (
    <VendorPage width="full">
      <PartnerReportView />
    </VendorPage>
  );
}
