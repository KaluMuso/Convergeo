import { LOCALES } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { VendorPage } from "../../_components/vendor-page";
import { PartnerManagerView } from "../_components/partner-manager-view";
import { requirePartnerADemoRoute } from "../_lib/partner-a-route";

type PageProps = { params: Promise<{ locale: string }> };

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function PartnerManagerPage({ params }: PageProps) {
  requirePartnerADemoRoute();
  const { locale } = await params;
  setRequestLocale(locale);
  return (
    <VendorPage width="full">
      <PartnerManagerView />
    </VendorPage>
  );
}
