import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { notFound } from "next/navigation";
import { setRequestLocale } from "next-intl/server";

import { isVendorCollectionsAccessible } from "../../../../lib/vendor-collections-access";
import { VendorPage } from "../../_components/vendor-page";

import { SchoolBundlesManager } from "./_components/school-bundles-manager";

import type { Metadata } from "next";

/** Flag-gated (`vendor_collections`) storefront collections CRUD. */
export const dynamic = "force-dynamic";

type PageProps = {
  params: Promise<{ locale: string }>;
};

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const vendor = (await loadNamespace(
    (LOCALES.includes(locale as Locale) ? locale : "en") as Locale,
    "vendor",
  )) as { collections: { title: string } };
  return { title: vendor.collections.title, robots: { index: false, follow: false } };
}

export default async function SchoolBundlesPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  if (!(await isVendorCollectionsAccessible())) {
    notFound();
  }
  return (
    <VendorPage width="form">
      <SchoolBundlesManager locale={locale} />
    </VendorPage>
  );
}
