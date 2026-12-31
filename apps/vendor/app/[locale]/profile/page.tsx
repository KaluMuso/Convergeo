import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { vendorTabTitle } from "../../../lib/page-title";
import { isShopStickerRouteAccessible } from "../../../lib/route-capabilities";
import { VendorPage } from "../_components/vendor-page";

import { ProfileEditor } from "./_components/profile-editor";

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
  const profile = vendorMessages.profile as { meta: { title: string; description: string } };
  return {
    title: vendorTabTitle(profile.meta.title),
    description: profile.meta.description,
    robots: { index: false, follow: false },
  };
}

export default async function ProfilePage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const showSticker = await isShopStickerRouteAccessible();

  return (
    <VendorPage width="form">
      <ProfileEditor showSticker={showSticker} />
    </VendorPage>
  );
}
