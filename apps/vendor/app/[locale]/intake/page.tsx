import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { notFound } from "next/navigation";
import { setRequestLocale } from "next-intl/server";

import { vendorTabTitle } from "../../../lib/page-title";
import { isIntakeRouteAccessible } from "../../../lib/route-capabilities";
import { VendorPage } from "../_components/vendor-page";

import { IntakeSessionList } from "./_components/intake-session-list";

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
  const intake = vendorMessages.intake as {
    meta: { title: string; description: string };
  };
  return {
    title: vendorTabTitle(intake.meta.title),
    description: intake.meta.description,
    robots: { index: false, follow: false },
  };
}

export default async function IntakePage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);

  if (!(await isIntakeRouteAccessible())) {
    notFound();
  }

  return (
    <VendorPage width="full">
      <IntakeSessionList locale={locale} />
    </VendorPage>
  );
}
