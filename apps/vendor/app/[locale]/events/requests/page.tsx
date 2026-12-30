import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { vendorTabTitle } from "../../../../lib/page-title";
import { VendorPage } from "../../_components/vendor-page";
import { CollabList } from "../collaborate/_components/collab-list";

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
  const events = vendorMessages.events as {
    collab: { meta: { title: string; description: string } };
  };
  return {
    title: vendorTabTitle(events.collab.meta.title),
    description: events.collab.meta.description,
    robots: { index: false, follow: false },
  };
}

export default async function CollaborationPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);

  return (
    <VendorPage width="full">
      <CollabList locale={locale} role="organiser" />
    </VendorPage>
  );
}
