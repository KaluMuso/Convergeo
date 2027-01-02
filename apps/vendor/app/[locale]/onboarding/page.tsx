import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { vendorTabTitle } from "../../../lib/page-title";
import { isBusinessTypesEnabled } from "../../../lib/route-capabilities";
import { VendorPage } from "../_components/vendor-page";
import { joinArchetype } from "../_lib/vendor-join";

import { OnboardingFlow } from "./_components/onboarding-flow";

import type { Metadata } from "next";

type PageProps = {
  searchParams: Promise<{ type?: string | string[] }>;
  params: Promise<{ locale: string }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const vendorMessages = await loadNamespace(locale as Locale, "vendor");
  const onboarding = vendorMessages.onboarding as {
    meta: { title: string; description: string };
  };
  return {
    title: vendorTabTitle(onboarding.meta.title),
    description: onboarding.meta.description,
    robots: { index: false, follow: false },
  };
}

export default async function OnboardingPage({ params, searchParams }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const showExtendedArchetypes = await isBusinessTypesEnabled();

  return (
    <VendorPage width="form">
      <OnboardingFlow
        initialArchetype={joinArchetype((await searchParams).type)}
        locale={locale}
        showExtendedArchetypes={showExtendedArchetypes}
      />
    </VendorPage>
  );
}
