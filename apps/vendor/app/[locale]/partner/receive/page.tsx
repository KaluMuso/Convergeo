import { LOCALES } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { VendorPage } from "../../_components/vendor-page";
import { PartnerReceiveView } from "../_components/partner-receive-view";
import { requirePartnerADemoRoute } from "../_lib/partner-a-route";

type PageProps = { params: Promise<{ locale: string }> };

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function PartnerReceivePage({ params }: PageProps) {
  requirePartnerADemoRoute();
  const { locale } = await params;
  setRequestLocale(locale);
  return (
    <VendorPage width="full">
      <PartnerReceiveView />
    </VendorPage>
  );
}
