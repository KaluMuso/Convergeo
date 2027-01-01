import { LOCALES } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { readStorefrontFlag } from "../../lib/api-route-probe";
import { resolveVendorBusinessType } from "../../lib/route-capabilities";

import { RouteMessages } from "./_components/route-messages";
import { VendorPage } from "./_components/vendor-page";
import { VendorHomeView } from "./orders/_components/vendor-home-view";

type PageProps = {
  params: Promise<{ locale: string }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function HomePage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const [businessType, questionsEnabled] = await Promise.all([
    resolveVendorBusinessType(),
    readStorefrontFlag("product_questions_enabled"),
  ]);

  return (
    <RouteMessages locale={locale} route="home">
      <VendorPage width="full" className="min-w-0 overflow-x-clip">
        <VendorHomeView
          questionsEnabled={questionsEnabled}
          locale={locale}
          businessType={businessType}
        />
      </VendorPage>
    </RouteMessages>
  );
}
