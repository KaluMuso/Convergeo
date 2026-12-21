import { LOCALES } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { adminNavPageMetadata } from "../../../lib/admin-page-metadata";
import { getAdminTranslator } from "../../../lib/admin-translator";
import { AdminPage } from "../_components/admin-page";

import { VendorListingPackBoard } from "./_components/VendorListingPackBoard";

import type { Metadata } from "next";

type PageProps = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  return adminNavPageMetadata(locale, "vendorListingPack");
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function VendorListingPackPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getAdminTranslator(locale, "admin.vendorListingPack");
  return (
    <AdminPage title={t("title")} subtitle={t("subtitle")} data-testid="vendor-listing-pack-page">
      <VendorListingPackBoard locale={locale} />
    </AdminPage>
  );
}
